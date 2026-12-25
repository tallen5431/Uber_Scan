"""What lite's one card says, in Python: the twin of /card-words.js and of
lite/lite.html's own words, for the panel lite draws with no browser
(rpi/lite_screen.py).

WHY A TWIN AND NOT A CALL. Lite's card was a Chromium page, and on a Zero 2 W
the browser alone commonly takes 150 MB (lite/README.md). The painter that
replaces it is a small Python process, and the words it prints are the page's
words: CHECK THE PHONE and its reasons, raw $/hr and $/mi, the boost, the
target line and the status line, worst first. Asking node for them on every
frame would keep a JavaScript engine running to save one file of sentences, so
this is a second copy of them, and a second copy is exactly how lite came to
say "camera ok · no card" over a card whose pay the box cut off (card-words.js
has the story). It is held to the page by one corpus run under both:
tests/fixtures/card-words.json, through card-words.js plus lite.html's own
script under node and through this file, case by case
(rpi/test_card_words.py). A change to one is a change to both, with a case.

WHAT IS NOT HERE, as in card-words.js. Nothing in this file decides anything.
The verdict, the rate, the doubt, the unsure and clipped payouts arrive on the
wire finished (scan_pi.emit); these functions only say what of a finished
reading may be shown, and in what words. No figure here feeds a colour, a
state or a rule.

JavaScript's rules where the page relies on them, because the page is the
reference: truthiness (an empty list is true there), Math.round's halves
(upward), and toFixed's exact-decimal rounding (22.5 prints "$23" as money(n,
0), where Python's "%.0f" says "22"). Each is a helper below, used wherever
the page leans on it.
"""

import copy
import decimal
import math

# --- card-words.js's constants ------------------------------------------------

NO_OFFER_SAID = 'scanner running, no offer on screen'
TAKEN_SCREENS = ('uber.nav', 'uber.planner', 'uber.pickupNav', 'dd.deliver', 'dd.pickup')
CHECK_THE_PHONE = 'CHECK THE PHONE'
UNSETTLED = ' \u2026'
RAW_HOUR_LABEL = 'raw $/hr'
PER_MILE_LABEL = '$/mi'

# --- lite/lite.html's constants: the same numbers and names as the page -------
#
# live.html's two clocks, with its reasons there: STALE_MS is how long the
# scanner may be silent before it is called gone; READ_STALE_MS how old a
# verdict may be before it is drawn as not now. rpi/test_card_words.py reads
# the page's own values and holds these to them.
STALE_MS = 12000
READ_STALE_MS = 16000

PHASE_LABEL = {'check': 'CHECKING', 'aim': 'AIM THE CAMERA', 'calibrated': 'CALIBRATED',
               'scanning': 'WAITING FOR AN OFFER', 'error': 'SCANNER PROBLEM'}
STATE_LABEL = {'go': 'ACCEPT', 'warn': 'CLOSE CALL', 'no': 'PASS'}
DOUBT_LABEL = {'pay': 'CHECK THE PAY', 'time': 'CHECK THE TIME', 'speed': 'CHECK THE DISTANCE',
               'leg': 'CHECK THE TIME', 'rate': 'CHECK PAY AND TIME', 'screen': 'NOT AN OFFER'}
BLIND_LABEL = {'stalled': 'CAMERA STALLED', 'dark': 'TOO DARK TO BE SURE'}

# The mark the page's stylesheet puts before the word (lite.html's
# #card.go #word::before and the rest), so the verdict is not carried by
# colour alone. Not a word the script writes, so not in the twin's compare.
MARK = {'go': '\u2713', 'warn': '\u2248', 'no': '\u2715', 'doubt': '?'}


# --- JavaScript's rules, where the page leans on them --------------------------

def truthy(v):
    """JavaScript's truthiness: [] and {} are true there, 0, '' and NaN not."""
    if v is None or v is False:
        return False
    if isinstance(v, (int, float)):
        return v == v and v != 0
    if isinstance(v, str):
        return v != ''
    return True


def is_number(v):
    """typeof v === 'number' (NaN and the infinities included, a bool not)."""
    return isinstance(v, (int, float)) and not isinstance(v, bool)


def num(v):
    """card-words.js num(): a number that is finite."""
    return is_number(v) and math.isfinite(v)


def gt(v, n):
    """`v > n` as the page asks it of a field that may be missing or null."""
    return is_number(v) and v > n


def js_round(x):
    """Math.round: halves go up, toward +infinity, not to the even. An int
    while it is one, a float past 2**53 so js_str prints it as the page
    does: "$1e+25" for a rate of 1e25, where str() of the int printed every
    digit (the review of the panel, Dec 2026)."""
    if not math.isfinite(x):
        return x                    # Math.round(Infinity) is Infinity; floor() raised
    r = math.floor(x + 0.5)
    return int(r) if abs(r) < 2 ** 53 else float(r)


def to_fixed(x, d):
    """Number.prototype.toFixed: the exact decimal value of the double,
    rounded half away from zero (the spec's "the larger n"), so 22.5 is "23"
    and 0.125 is "0.13", where Python's "%.*f" rounds both to the even.
    From 1e21 up, and for NaN and the infinities, toFixed hands back the
    number's own string, as here: quantize past its 28 digits raised
    InvalidOperation on money(1e27, 2), which the page prints, and the
    painter went black on every replay of that reading (the review of the
    panel, Dec 2026)."""
    if not math.isfinite(x) or abs(x) >= 1e21:
        return js_str(x)
    q = decimal.Decimal(1).scaleb(-d)
    v = decimal.Decimal(x).quantize(q, rounding=decimal.ROUND_HALF_UP)
    return '{:f}'.format(v)


def js_str(v):
    """What `'...' + v` prints for the values the wire can carry."""
    if v is None:
        return 'null'
    if v is True:
        return 'true'
    if v is False:
        return 'false'
    if is_number(v):
        if v != v:
            return 'NaN'
        if math.isinf(v):
            return 'Infinity' if v > 0 else '-Infinity'
        if float(v).is_integer() and abs(v) < 1e21:
            return str(int(v))
        return repr(float(v))
    return str(v)


def _label(table, key):
    return table.get(key) if isinstance(key, str) else None


def _named(r):
    places = r.get('places')
    if not truthy(places):
        return []
    if isinstance(places, (list, tuple)):
        return [p for p in places if truthy(p)]
    return []


# --- card-words.js -------------------------------------------------------------

def no_verdict_said(r):
    """card-words.js noVerdictSaid, without `ends` (lite has no map-view.js,
    and the names themselves give the same answer there)."""
    if not truthy(r):
        return NO_OFFER_SAID
    if truthy(r.get('clipped')):
        return 'pay at the box edge \u2014 not trusted'
    if truthy(r.get('notAnOffer')):
        return NO_OFFER_SAID
    paid = gt(r.get('pay'), 0)
    if not paid and r.get('screen') in TAKEN_SCREENS:
        return NO_OFFER_SAID
    if paid:
        return 'pay, no time \u2014 box may cut it off'
    if (gt(r.get('minutes'), 0) or r.get('deliverBy') is not None
            or is_number(r.get('miles')) or _named(r)):
        return 'no pay read \u2014 box may cut it off'
    return NO_OFFER_SAID


def phone_said(r):
    """card-words.js phoneSaid: the reason to look at the phone, or None."""
    said = no_verdict_said(r)
    if said == NO_OFFER_SAID:
        return None
    if truthy(r.get('clipped')) or gt(r.get('pay'), 0):
        return said
    return said if (r.get('deliverBy') is not None or _named(r)) else None


def raw_per_hour(r):
    """card-words.js rawPerHour: pay over the card's time, nothing taken off."""
    if not truthy(r) or not truthy(r.get('ready')) or r.get('state') == 'doubt':
        return None
    over = r.get('cardMinutes') if num(r.get('cardMinutes')) else r.get('minutes')
    billed = r.get('billedMinutes') if num(r.get('billedMinutes')) else over
    if not num(over) or not over > 0 or not num(billed) or not billed > 0 \
            or not num(r.get('pay')):
        return None
    v = r.get('grossPerHour') if num(r.get('grossPerHour')) else r['pay'] / (over / 60.0)
    return v if num(v) else None


def raw_per_mile(r):
    """card-words.js rawPerMile: pay over the miles, nothing taken off."""
    if not truthy(r) or not truthy(r.get('ready')):
        return None
    if r.get('state') == 'doubt' and r.get('doubt') != 'time':
        return None
    if truthy(r.get('milesUncertain')):
        return None
    if not num(r.get('pay')) or not num(r.get('miles')) or not r['miles'] >= 0.1:
        return None
    v = r['pay'] / r['miles']
    return v if num(v) else None


def boost_said(r):
    """card-words.js boostSaid: "incl. $2.93 Boost" or "... Peak Pay"."""
    if not truthy(r) or not truthy(r.get('ready')) or r.get('state') == 'doubt':
        return None
    b, pay = r.get('boost'), r.get('pay')
    if not num(b) or not b > 0 or not num(pay) or not b < pay:
        return None
    return 'incl. $' + to_fixed(b, 2) + (' Peak Pay' if r.get('app') == 'doordash' else ' Boost')


# card-words.js's names, for the twin test that asks both by the same name.
BY_JS_NAME = {'noVerdictSaid': no_verdict_said, 'phoneSaid': phone_said,
              'rawPerHour': raw_per_hour, 'rawPerMile': raw_per_mile,
              'boostSaid': boost_said}


# --- lite/lite.html's own words --------------------------------------------------

def money(n, d):
    """lite.html money(): a minus only on what is printed."""
    if not num(n):
        return '--'
    v = to_fixed(abs(n), d)
    return ('-$' if n < 0 and float(v) != 0 else '$') + v


def rate_text(n):
    """lite.html rateText(): one decimal under $100, whole dollars over, asked
    of the tenth it prints as."""
    if not num(n):
        return '--'
    r = js_round(n * 10) / 10.0     # 1.7e308 * 10 is Infinity, which floor() raised on
    a = abs(r)
    return ('-$' if r < 0 else '$') + (js_str(js_round(a)) if a >= 100 else to_fixed(a, 1))


def age(ms):
    """lite.html age(): a missing age is too old to vouch for, never fresh."""
    return ms if num(ms) and ms >= 0 else READ_STALE_MS + 1


def new_state():
    """lite.html's variables, as they are before anything has arrived."""
    return {'last': None, 'readAt': 0, 'seenAt': 0, 'socketUp': False,
            'phase': None, 'scanner': None,
            'beat': {'blind': None, 'tooBright': False, 'tooDim': False, 'notSaving': None,
                     'heatGuard': False, 'throttled': None, 'cpuC': None}}


def take(state, msg, now):
    """lite.html take(): one message off the stream, into the state.

    The page's gps.fix / drivingUntil is left out: it feeds only the page's
    build reload, which a painter does not do (a unit restart after an update
    replaces it)."""
    beat = state['beat']
    if not truthy(msg.get('replay')):
        state['seenAt'] = now
    if truthy(msg.get('phase')):
        state['phase'] = msg
    elif state['phase'] is not None and state['phase'].get('phase') == 'scanning':
        state['phase'] = None
    if 'blind' in msg:
        beat['blind'] = msg['blind'] if truthy(msg['blind']) else None
    if truthy(msg.get('phase')):
        beat['blind'] = None
    if 'tooBright' in msg:
        beat['tooBright'] = truthy(msg['tooBright'])
    if 'tooDim' in msg:
        beat['tooDim'] = truthy(msg['tooDim'])
    if 'notSaving' in msg:
        beat['notSaving'] = msg['notSaving'] if truthy(msg['notSaving']) else None
    if 'heatGuard' in msg:
        beat['heatGuard'] = truthy(msg['heatGuard'])
    if 'throttled' in msg:
        beat['throttled'] = msg['throttled'] if truthy(msg['throttled']) else None
    if 'cpuC' in msg:
        beat['cpuC'] = msg['cpuC'] if is_number(msg['cpuC']) else None
    if 'ready' in msg:
        state['last'] = msg
        state['readAt'] = (now - age(msg.get('ageMs'))) if truthy(msg.get('replay')) else now
    sc = state['scanner']
    if sc is not None and not truthy(msg.get('replay')) and truthy(sc.get('enabled')):
        sc['running'] = True
        sc['error'] = None


def status_line(state, now):
    """lite.html statusLine(): (words, level), worst first."""
    beat, phase, scanner, r = state['beat'], state['phase'], state['scanner'], state['last']
    seen = state['seenAt']
    quiet = now - seen
    p = phase.get('phase') if phase else None
    if not state['socketUp']:
        return 'not connected to the rig', 'bad'
    if scanner is not None and scanner.get('enabled') is False:
        return 'scanner is off on this server', 'bad'
    if scanner is not None and truthy(scanner.get('enabled')) and not truthy(scanner.get('running')) \
            and truthy(scanner.get('error')):
        return 'scanner stopped: ' + js_str(scanner['error']), 'bad'
    if p == 'error':
        m = phase.get('message')
        return 'scanner problem' + (': ' + js_str(m) if truthy(m) else ''), 'bad'
    if not seen or quiet > STALE_MS:
        return (('nothing from the camera for %d s' % js_round(quiet / 1000.0)) if seen
                else 'waiting for the camera'), 'bad'
    if beat['blind'] == 'stalled':
        return 'camera stalled \u2014 reseat its cable if it stays', 'bad'
    if beat['blind'] == 'dark':
        return 'too dark \u2014 phone in the mount, screen on?', 'warn'
    th = beat['throttled']
    now_words = th.get('now') if isinstance(th, dict) else None
    word = now_words[0] if isinstance(now_words, list) and now_words else None
    if word == 'under-voltage':
        return 'LOW POWER \u2014 check the power lead', 'bad'
    if beat['notSaving']:
        return 'offers log not saving', 'warn'
    if p == 'aim':
        return 'aim the camera at the phone', 'warn'
    if p in ('check', 'calibrated'):
        return 'calibrating', 'warn'
    if beat['tooBright']:
        return 'phone too bright \u2014 turn it down a notch', 'warn'
    if beat['tooDim']:
        return 'phone too dim \u2014 turn it up', 'warn'
    if beat['heatGuard']:
        c = beat['cpuC']
        return 'HOT' + ((' ' + js_str(js_round(c)) + '\u00b0C') if is_number(c) else ''), 'warn'
    fresh = r is not None and now - state['readAt'] <= READ_STALE_MS
    if r is not None and truthy(r.get('ready')) and fresh:
        return 'camera ok', 'ok'
    if r is not None and fresh:
        if phone_said(r):
            return 'camera ok', 'warn'
        said = no_verdict_said(r)
        if said != NO_OFFER_SAID:
            return 'camera ok \u00b7 ' + said, 'warn'
    return 'camera ok \u00b7 no card', 'ok'


def card_view(state, now):
    """lite.html render(), as the strings and classes it would set.

    Keys are the page's element ids (word, rate, unit, target, rawhr, lRawhr,
    pmi, lPmi, pay, lPay, min, lMin, mi), plus `cardClass` (#card's class),
    `status` and `level` (the line and its dot), and two the page shows by
    other means: `boost`, which showTargetLine appends to `target` only where
    the line keeps its one row (a measurement, so the painter makes it), and
    `mark`, the stylesheet's ✓ ≈ ✕ ? before the word.
    """
    words, level = status_line(state, now)
    beat, r, phase = state['beat'], state['last'], state['phase']
    p = phase.get('phase') if phase else None
    faulty = (not state['socketUp']) or p == 'error' or truthy(beat['blind'])
    v = {'unit': '/hr', 'lRawhr': RAW_HOUR_LABEL, 'lPmi': PER_MILE_LABEL, 'lMi': 'miles',
         'status': words, 'level': level, 'boost': None, 'mark': None}
    if r is None or not truthy(r.get('ready')) or faulty:
        why = (phone_said(r) if (not faulty and r is not None and (not p or p == 'scanning')
                                 and now - state['readAt'] <= READ_STALE_MS) else None)
        if not state['socketUp']:
            word = 'NOT CONNECTED'
        elif truthy(beat['blind']):
            word = _label(BLIND_LABEL, beat['blind']) or 'CANNOT SEE'
        elif why:
            word = CHECK_THE_PHONE
        else:
            word = _label(PHASE_LABEL, p) or 'WAITING FOR AN OFFER'
        v.update(cardClass='fault' if faulty else 'empty', word=word, rate='--',
                 target=why or '', rawhr='--', pmi='--', pay='--', min='--', mi='--',
                 lPay='pay', lMin='minutes')
        return v

    stale = now - state['readAt'] > READ_STALE_MS
    doubt = r.get('state') == 'doubt'
    st = r.get('state') if _label(STATE_LABEL, r.get('state')) else None
    cls = 'doubt' if doubt else (st or 'empty')
    settled = truthy(r.get('locked')) and r.get('whole') is not False
    if doubt:
        word = _label(DOUBT_LABEL, r.get('doubt')) or 'READ AGAIN'
    else:
        word = (_label(STATE_LABEL, r.get('state')) or '') + ('' if settled else UNSETTLED)
    t = ('target ' + money(r['target'], 0) + '/hr') if is_number(r.get('target')) else ''
    if gt(r.get('cost'), 0) and is_number(r.get('costPerMile')):
        t += (' \u00b7 ' if t else '') + 'after ' + money(r['costPerMile'], 2) + '/mi costs'
    elif truthy(r.get('uncosted')):
        t += (' \u00b7 ' if t else '') + 'no distance \u2014 rate is a ceiling'
    shown = r.get('cardMinutes') if is_number(r.get('cardMinutes')) else r.get('minutes')
    v.update(cardClass=cls + (' stale' if stale else ''), word=word,
             mark=MARK.get(cls),
             rate='--' if doubt else rate_text(r.get('perHour')),
             target=t, boost=boost_said(r),
             lPay='pay ?' if r.get('cropFrom') == 'found' else 'pay',
             pay=money(r.get('pay'), 2),
             min=js_str(js_round(shown)) if num(shown) else '--',
             lMin='min left' if truthy(r.get('fromDeadline')) else 'minutes',
             mi=to_fixed(r['miles'], 1) if num(r.get('miles')) else '--',
             rawhr=rate_text(raw_per_hour(r)),
             pmi=money(raw_per_mile(r), 2))
    return v


def run_case(case, base=0):
    """A corpus case (tests/fixtures/card-words.json `cards`) played into a
    fresh state as the page would get it: the stream opened, the status
    request answered with the case's `scanner`, each step a message, a drop
    (`down`) or a reopen (`up`, which asks the status again), at `at` ms after
    `base`. Returns the state and the time the card is read at. The twin test
    drives the page the same way; rpi/lite_screen.py --case draws one."""
    def seed():
        sc = case.get('scanner')
        return copy.deepcopy(sc) if truthy(sc) else None
    state = new_state()
    state['socketUp'], state['scanner'] = True, seed()
    for step in case.get('steps', []):
        now = base + step.get('at', 0)
        if step.get('down'):
            state['socketUp'] = False
        elif step.get('up'):
            state['socketUp'], state['scanner'] = True, seed()
        else:
            take(state, copy.deepcopy(step['msg']), now)
    return state, base + case.get('now', 0)


def target_line(view, fits=lambda text: True):
    """The line under the rate as showTargetLine draws it: the boost after
    the target where `fits` says the line keeps its one row, else left off."""
    t, b = view.get('target') or '', view.get('boost')
    if not b:
        return t
    joined = t + (' \u00b7 ' if t else '') + b
    return joined if fits(joined) else t
