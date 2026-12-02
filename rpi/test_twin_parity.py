"""The two parsers' WHOLE answers, held equal over the corpus and its misreads.

    python3 rpi/test_twin_parity.py

rpi/offer_parser.py and offer-parser.js read the same cards the same way, and
the corpus (tests/fixtures/cases.json) is what was meant to keep them so. But
rpi/test_parser.py and tests/corpus.test.js each assert only the keys a case
names in `expect`: placeEnds, placeDoors, pickupLine, endRefused, boost,
product, legDetail and the rest could drift between the ports on every card
no case happens to name, and the map pins on the rig and in the browser would
then differ with no test failing. AUDITS-DONE recorded parity as one-off
sweeps ("both ports agree on all 735 distinct corpus texts"), never as a
standing check.

Measured the day this was written: every distinct text in cases.json and
sequences.json, plus 4,500 OCR-style misreads of them, through both ports'
parse(), rate() and the screen readers — no difference anywhere. So the guard
cost nothing to add and catches the next drift on the day it is made.

What is compared, per text, as normalised JSON (keys sorted, floats to six
places, a whole float written as the integer JavaScript writes, NaN and the
infinities spelled out because JSON.stringify would flatten them to null):
parse(); rate() of that port's own parse under the defaults and under one
custom settings set; screen_type, delivered_screen, find_planner,
sheet_dropoff, place_popup, find_address, dd_pickup_from; map_label plain and
clipped.

The misreads are fixed-seed: the same 1,500 every run, so a failure here is
reproducible from the printed text, never a flake. Substitutions are drawn
from the characters tesseract actually confuses on these cards ($/S/5/§,
0/O/Q/o, 1/l/I/|/i, B/8, Z/2, the punctuation and brackets).

Skipped where there is no node, as the other suites that run node skip.
"""

import json
import math
import os
import random
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
ROOT = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import offer_parser as P                                       # noqa: E402

if not shutil.which('node'):
    print('no node on this machine — skipping the twin parity checks')
    sys.exit(0)

FIX = os.path.join(ROOT, 'tests', 'fixtures')

# One custom settings set beside the defaults: every knob rate() reads moved
# off its default, and a clock, so a card with only a deadline is judged too
# (without nowMinutes both ports leave it unjudged and the deadline arithmetic
# would never be compared).
CUSTOM = {'target': 31, 'band': 9, 'costPerMile': 0.42, 'pad': 4,
          'secondsPerItem': 40, 'nowMinutes': 1130}

MUTATIONS = 1500
SEED = 20261202
CONFUSED = '$S5§0OQo1lI|iB8Z2.,:;()-&+'


def corpus_texts():
    cases = json.load(open(os.path.join(FIX, 'cases.json')))
    seqs = json.load(open(os.path.join(FIX, 'sequences.json')))
    seen, out = set(), []

    def add(t):
        if isinstance(t, str) and t not in seen:
            seen.add(t)
            out.append(t)

    # Every `text` in every section, not only parse and rate: the planner,
    # places, screens, sheets, popups and map-label cases are cards too, and
    # the two named sections alone held 338 of the 800-odd distinct texts.
    def walk(v, key=None):
        if isinstance(v, dict):
            for k, x in v.items():
                walk(x, k)
        elif isinstance(v, list):
            for x in v:
                walk(x, key)
        elif key == 'text':
            add(v)

    walk(cases)
    for s in seqs.get('sequences', []):
        for e in s.get('events', []):
            for v in e.values():
                add(v)
    return out


def misread(text, rng):
    """One to three of the faults tesseract makes, at random places."""
    chars = list(text)
    for _ in range(rng.randint(1, 3)):
        kind = rng.randrange(4)
        at = rng.randrange(len(chars) + 1)
        if kind == 0 and chars:
            chars[min(at, len(chars) - 1)] = rng.choice(CONFUSED)
        elif kind == 1 and chars:
            del chars[min(at, len(chars) - 1)]
        elif kind == 2:
            chars.insert(at, rng.choice(CONFUSED))
        else:
            chars.insert(at, '\n')
    return ''.join(chars)


def all_texts():
    base = corpus_texts()
    rng = random.Random(SEED)
    seen = set(base)
    extra = []
    tries = 0
    while len(extra) < MUTATIONS and tries < MUTATIONS * 4:
        tries += 1
        t = misread(rng.choice(base), rng)
        if t not in seen:
            seen.add(t)
            extra.append(t)
    return base, extra


def norm(v):
    """The one shape both languages can be compared in."""
    if isinstance(v, bool) or v is None or isinstance(v, str):
        return v
    if isinstance(v, (int, float)):
        if isinstance(v, float):
            if math.isnan(v):
                return '@nan'
            if math.isinf(v):
                return '@inf' if v > 0 else '@-inf'
            v = round(v, 6)
            if v == int(v):
                return int(v)
            return v
        return v
    if isinstance(v, dict):
        return {str(k): norm(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [norm(x) for x in v]
    return repr(v)


def py_answers(text):
    p = P.parse(text)
    return {
        'parse': p,
        'rate': P.rate(p),
        'rateCustom': P.rate(p, CUSTOM),
        'screenType': P.screen_type(text),
        'deliveredScreen': P.delivered_screen(text),
        'findPlanner': P.find_planner(text),
        'sheetDropoff': P.sheet_dropoff(text),
        'placePopup': P.place_popup(text),
        'findAddress': P.find_address(text),
        'ddPickupFrom': P.dd_pickup_from(text),
        'mapLabel': P.map_label(text),
        'mapLabelClipped': P.map_label(text, True),
    }


# One node process answers every text, through offer-parser.js as the browser
# and the server load it. The replacer spells NaN and the infinities as the
# Python side does, and `undefined` as null: JSON.stringify drops an undefined
# property, where the Python twin would carry the key as None. A thrown
# function is caught per text and answered as '@threw', so one bad text is
# one named failure, not a stopped run.
NODE = r"""
const P = require(process.argv[1]);
const custom = JSON.parse(process.argv[2]);
const texts = JSON.parse(require('fs').readFileSync(0, 'utf8'));
function guard(f) { try { return f(); } catch (e) { return '@threw ' + e.message; } }
const out = texts.map((t) => {
  const p = guard(() => P.parse(t));
  const ok = p && typeof p === 'object';
  return {
    parse: p,
    rate: ok ? guard(() => P.rate(p)) : '@noparse',
    rateCustom: ok ? guard(() => P.rate(p, custom)) : '@noparse',
    screenType: guard(() => P.screenType(t)),
    deliveredScreen: guard(() => P.deliveredScreen(t)),
    findPlanner: guard(() => P.findPlanner(t)),
    sheetDropoff: guard(() => P.sheetDropoff(t)),
    placePopup: guard(() => P.placePopup(t)),
    findAddress: guard(() => P.findAddress(t)),
    ddPickupFrom: guard(() => P.ddPickupFrom(t)),
    mapLabel: guard(() => P.mapLabel(t)),
    mapLabelClipped: guard(() => P.mapLabel(t, true)),
  };
});
process.stdout.write(JSON.stringify(out, (k, v) => {
  if (v === undefined) return null;
  if (typeof v === 'number' && !isFinite(v)) {
    return isNaN(v) ? '@nan' : v > 0 ? '@inf' : '@-inf';
  }
  return v;
}));
"""


def js_answers(texts):
    got = subprocess.run(
        ['node', '-e', NODE, os.path.join(ROOT, 'offer-parser.js'), json.dumps(CUSTOM)],
        input=json.dumps(texts), capture_output=True, text=True, timeout=600)
    if got.returncode != 0:
        print('FAIL  node did not answer: %s' % got.stderr.strip()[-800:])
        sys.exit(1)
    return json.loads(got.stdout)


def first_difference(a, b, path=''):
    """Where two normalised answers part, as a readable path."""
    if isinstance(a, dict) and isinstance(b, dict):
        for k in sorted(set(a) | set(b)):
            if k not in a:
                return '%s.%s: python has no such key, js %r' % (path, k, b[k])
            if k not in b:
                return '%s.%s: js has no such key, python %r' % (path, k, a[k])
            d = first_difference(a[k], b[k], path + '.' + k)
            if d:
                return d
        return None
    if isinstance(a, list) and isinstance(b, list):
        if len(a) != len(b):
            return '%s: python %d items, js %d' % (path, len(a), len(b))
        for i, (x, y) in enumerate(zip(a, b)):
            d = first_difference(x, y, '%s[%d]' % (path, i))
            if d:
                return d
        return None
    if a != b:
        return '%s: python %r, js %r' % (path, a, b)
    return None


def compare(texts, js, label):
    """(checks, failures) over one set of texts; prints the first few."""
    checks = fails = 0
    shown = 0
    for text, j in zip(texts, js):
        try:
            py = norm(py_answers(text))
        except Exception as e:                                  # noqa: BLE001
            py = {'parse': '@threw %s' % e}
        jn = norm(j)
        for key in sorted(set(py) | set(jn)):
            checks += 1
            d = first_difference(py.get(key, '@absent'), jn.get(key, '@absent'), key)
            if d:
                fails += 1
                if shown < 12:
                    shown += 1
                    print('FAIL  %s %r\n      %s' % (label, text[:160], d))
    return checks, fails


def self_check():
    """The comparison itself must be able to fail: a drift planted in one
    port's answer is found, and the normaliser does not paper over a real
    difference while it evens out JSON's spelling of the same number."""
    ok = 0
    bad = []
    def want(name, cond):
        nonlocal ok
        if cond:
            ok += 1
        else:
            bad.append(name)
    want('3.0 and 3 are one number', norm(3.0) == norm(3))
    want('a rounding speck is not a difference', norm(0.1 + 0.2) == norm(0.3))
    want('a cent is a difference', norm(12.34) != norm(12.35))
    want('NaN is not null', norm(float('nan')) != norm(None))
    want('a tuple reads as the list JS gives', norm((1, 'a')) == norm([1, 'a']))
    a = {'parse': {'placeEnds': ['Larch Way', 'Teal Ct'], 'pay': 9.5}}
    b = {'parse': {'placeEnds': ['Larch Way', 'Teal Ct.'], 'pay': 9.5}}
    want('a drifted place end is found', first_difference(norm(a), norm(b)))
    c = {'parse': {'pay': 9.5, 'boost': None}}
    want('a key one port lacks is found',
         first_difference(norm(c), norm({'parse': {'pay': 9.5}})))
    want('equal answers agree', first_difference(norm(a), norm(a)) is None)
    return ok, bad


def main():
    base, extra = all_texts()
    ok, bad = self_check()
    for name in bad:
        print('FAIL  self-check: %s' % name)
    texts = base + extra
    js = js_answers(texts)
    if len(js) != len(texts):
        print('FAIL  node answered %d texts of %d' % (len(js), len(texts)))
        sys.exit(1)
    c1, f1 = compare(base, js[:len(base)], 'corpus')
    c2, f2 = compare(extra, js[len(base):], 'misread')
    # A floor on what was compared, so a fixture file that stopped loading, or
    # a generator that stopped producing, cannot pass as "no differences".
    if len(base) < 500 or len(extra) < MUTATIONS:
        print('FAIL  too few texts compared: %d corpus, %d misread'
              % (len(base), len(extra)))
        f1 += 1
    total_ok = ok + (c1 - f1) + (c2 - f2)
    total_bad = len(bad) + f1 + f2
    print('%d corpus texts, %d misreads, both ports' % (len(base), len(extra)))
    if total_bad:
        print('\n%d passed, %d FAILED' % (total_ok, total_bad))
        sys.exit(1)
    print('\nall %d twin parity checks passed' % total_ok)


main()
