"""The faults that only show up when a cold branch finally runs.

    python3 rpi/test_lint.py

Every other suite here runs code and checks what it did. That leaves one class
of fault entirely uncovered: a name that does not exist, on a line nothing has
executed yet. A typo inside an `except` handler, a variable renamed in one
branch and not the other, a helper deleted while one caller was missed — none
of it is a syntax error, none of it fails an import, and all of it waits.

This project is exactly where that hurts. The paths that never run in a test
are the error paths, and the error paths run in a car, at night, on a machine
with no console, in the branch that was supposed to explain what went wrong.

pyflakes answers that statically, so it is asked. Only the checks that are
about correctness rather than taste: undefined names, unused imports, names
redefined before use, broken format strings. Line lengths and where the blank
lines go are not what this is for — this file has opinions about nothing.

Skipped where flake8 is not installed, like every other optional dependency
here. It is not a runtime dependency of the rig and must never become one.
"""

import fnmatch
import glob
import os
import re
import shutil
import subprocess
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, 'rpi'))
ok = bad = 0

# The pyflakes codes, and what each one is actually about. Named rather than
# passed as a bare "--select=F" so that adding one is a decision someone made.
CODES = {
    'F401': 'imported and never used',
    'F402': 'an import shadowed by a loop variable',
    'F403': 'a star import, which hides what is defined',
    'F405': 'a name that may be coming from a star import',
    'F501': 'a broken percent format',
    'F502': 'a percent format given a dict where it wanted a tuple',
    'F506': 'a percent format mixing positional and named',
    'F507': 'a percent format whose placeholders and arguments disagree',
    'F521': 'a broken .format() call',
    'F522': 'a .format() given a name it has no placeholder for',
    'F524': 'a .format() missing an argument',
    'F601': 'a membership test that is always true',
    'F631': 'an assertion on a tuple, which is always true',
    'F632': 'is-comparison against a literal, which is not equality',
    'F633': 'an invalid print usage',
    'F701': 'a break outside a loop',
    'F702': 'a continue outside a loop',
    'F706': 'a return outside a function',
    'F707': 'a bare except before a specific one, which swallows it',
    'F811': 'redefined before the first one was used',
    'F821': 'a name that does not exist',
    'F822': 'an __all__ naming something undefined',
    'F823': 'a local used before it is assigned',
    'F841': 'a local assigned and never read',
}


def eq(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


if shutil.which('flake8') is None:
    print('no flake8 on this machine — skipping the static checks')
    sys.exit(0)

files = sorted(f for f in os.listdir(os.path.join(ROOT, 'rpi')) if f.endswith('.py'))
ok_('there are python files to check', len(files) > 5)

proc = subprocess.run(
    ['flake8', '--select=' + ','.join(sorted(CODES)),
     '--format=%(path)s:%(row)d:%(code)s:%(text)s']
    + [os.path.join('rpi', f) for f in files],
    cwd=ROOT, capture_output=True, text=True, timeout=300)

# flake8 exits 1 when it has findings and something else when it could not run
# at all — a missing plugin, an unreadable file. Those are not a clean pass.
ok_('flake8 ran (exit %d)' % proc.returncode, proc.returncode in (0, 1))
if proc.returncode not in (0, 1):
    print(proc.stderr[-600:])

findings = [line for line in proc.stdout.strip().split('\n') if line]
by_code = {}
for line in findings:
    parts = line.split(':', 3)
    if len(parts) == 4:
        by_code.setdefault(parts[2], []).append('%s:%s %s' % (parts[0], parts[1], parts[3]))

for code in sorted(CODES):
    hits = by_code.get(code, [])
    eq('nothing %s (%s)' % (CODES[code], code), hits, [])

eq('nothing else pyflakes objects to',
   sorted(set(by_code) - set(CODES)), [])

# The gate is only worth having if it would actually catch something, and a
# selection list that has gone stale — a code renamed upstream, a typo in one
# of the entries above — fails open and silently. So it is aimed at a file that
# is definitely wrong.
broken = os.path.join(ROOT, 'rpi', '.lint-probe.py')
try:
    with open(broken, 'w') as fh:
        fh.write('import os\n\n\ndef f():\n    return nothing_defined_here + os.sep\n')
    probe = subprocess.run(
        ['flake8', '--select=' + ','.join(sorted(CODES)), broken],
        cwd=ROOT, capture_output=True, text=True, timeout=120)
    ok_('the gate catches a name that does not exist', 'F821' in probe.stdout)
finally:
    try:
        os.remove(broken)
    except OSError:
        pass

# --- nothing the rig writes may become a commit ----------------------------
#
# A different class of fault that also only shows up on the machine: a file the
# code creates at runtime, inside its own checkout, that nobody told git to
# ignore. `git add -A` on the Pi then commits it. `rpi/.camera.lock` was one,
# and it holds a pid — a working directory's worth of state pushed to a public
# remote because one line was missed in a file nothing checks.
#
# So the list is derived from the code rather than kept by hand: every literal
# joined onto this directory that is not a source file the repo ships.
WRITES = re.compile(
    r"os\.path\.join\(\s*(?:HERE|os\.path\.dirname\(os\.path\.abspath\(__file__\)\))"
    r"\s*,\s*'([^']+)'")

ignored = []
gitignore = os.path.join(ROOT, '.gitignore')
if os.path.exists(gitignore):
    ignored = [l.strip() for l in open(gitignore) if l.strip()
               and not l.strip().startswith('#')]


def is_ignored(name):
    """Would git leave `rpi/<name>` alone?"""
    return any(fnmatch.fnmatch('rpi/' + name, pattern.rstrip('/'))
               or fnmatch.fnmatch(name, pattern.rstrip('/'))
               for pattern in ignored)


ok_('the repo has a .gitignore at all', bool(ignored))
written = set()
for path in sorted(glob.glob(os.path.join(ROOT, 'rpi', '*.py'))):
    if os.path.basename(path).startswith('test_'):
        continue
    for name in WRITES.findall(open(path).read()):
        # Source the repo ships is not something the rig wrote.
        if os.path.exists(os.path.join(ROOT, 'rpi', name)) and name.endswith('.py'):
            continue
        written.add(name)

ok_('the scan found the files the rig writes', len(written) >= 3)
for name in sorted(written):
    ok_('rpi/%s is ignored, so it cannot be committed' % name, is_ignored(name))

# ...and the fallback names handoff.py uses where there is no RAM disk, which
# are built rather than written out as literals.
import handoff as HO                                          # noqa: E402
# Every request handoff.py names, and the picture. `.dropoff` was missing from
# this list while .gitignore covered it, so nothing would have noticed it go.
FALLBACKS = (HO.VIEWING, HO.CROPBOX, HO.DROPOFF, HO.SETTINGS,
             HO.SNAP, HO.FRAME_LEGACY)
for base in FALLBACKS:
    ok_('the fallback %s is ignored' % base, is_ignored(base))
# ...and the scan loop's note to the run after it. Its name is built the same
# way, so the scan above cannot see it, and it is no request, so it is not one
# of the list.
ok_('the fallback %s is ignored' % HO.STALLED, is_ignored(HO.STALLED))

# Every one of them is written through a temporary and renamed into place, and
# the temporary names are not all `<name>.part`: the crop endpoint appends a pid
# and a counter so two drags arriving together cannot interleave into one file.
# Naming them exactly is what left three of these committable.
for base in FALLBACKS:
    for suffix in ('.part', '.4321.7.part', '.tmp'):
        ok_('...and %s%s with it' % (base, suffix), is_ignored(base + suffix))

# ...and what the web server writes, which the scan above never read.
#
# It reads rpi/*.py, and the rig has a second writer: server.js keeps its own
# files beside the journal, and the journal is rpi/journal.jsonl unless JOURNAL
# moves it — so by default every one of them lands in the checkout. Three did
# and nothing ignored them: holding.json, which is the order in the car and
# where it is going; places.json, the places read off the cards with a pin on
# each, some of them where customers live; and config-backup.json, the rig's
# calibration as the sync delivers it. `git add -A` in that checkout would
# commit all three, the way it once committed the camera lock.
#
# Derived from the code for the reason the rule above is: the next file joined
# onto the journal's directory is named in server.js and nowhere else. Two of
# the three are written through a pid-suffixed temporary, so that shape is
# asked about too.
SERVER_WRITES = re.compile(
    r"path\.join\(\s*path\.dirname\(JOURNAL_PATH\)\s*,\s*'([^']+)'")
_server = open(os.path.join(ROOT, 'server.js'), encoding='utf-8').read()
beside = sorted(set(SERVER_WRITES.findall(_server)))
ok_('the scan found what server.js writes beside the journal (%s)'
    % ', '.join(beside), len(beside) >= 3)
for name in beside:
    ok_('rpi/%s, which server.js keeps beside the journal, is ignored' % name,
        is_ignored(name))
    # A file, that is. A directory is made with mkdir and has no temporary.
    if '.' in name:
        ok_('...and its temporary rpi/%s.4321.7.part with it' % name,
            is_ignored(name + '.4321.7.part'))
# A directory among them — 📷 Snap's folders are one — is only ignored if what
# goes INSIDE it is, which a pattern match on the bare name cannot say. Asked
# of git itself, which is the only authority on what `git add -A` would take.
_git = shutil.which('git')
for name in beside:
    if '.' in name or not _git:
        continue
    _inside = 'rpi/%s/2026-10-07_21-14-03/panel.png' % name
    ok_('%s, inside a directory server.js makes, is ignored by git' % _inside,
        subprocess.run([_git, '-C', ROOT, 'check-ignore', '-q', _inside]).returncode == 0)

# ...and the map bands the scanner keeps beside the journal (MAP_BANDS_DIR in
# scan_pi.py): joined onto the journal's directory, so the scan above cannot
# see them, and a picture of the app's map round a customer's door.
try:
    import scan_pi as _SP                                     # noqa: E402
    _bands = os.path.relpath(_SP.map_bands_dir(os.path.join(ROOT, 'rpi', 'journal.jsonl')),
                             ROOT)
    eq('the map bands live in rpi/mapbands by default', _bands, os.path.join('rpi', 'mapbands'))
except ImportError:                                           # no OpenCV here
    _bands = os.path.join('rpi', 'mapbands')
if _git:
    for _f in ('o-123.jpg', 'o-123.json', 'o-123.jpg.part'):
        ok_('%s/%s is ignored by git' % (_bands, _f),
            subprocess.run([_git, '-C', ROOT, 'check-ignore', '-q',
                            os.path.join(_bands, _f)]).returncode == 0)

# ...and the rule the paragraph above STATES is now the rule this file ENFORCES,
# which it did not. It asserted that both name shapes are gitignored — a fact
# about `.gitignore` — and said in prose that the crop endpoint appends a pid
# and a counter so two writes cannot interleave. Three other sites wrote a fixed
# `<name>.part` and nothing asked.
#
# Measured on the real server before it was fixed: two concurrent POSTs of 600
# places and 1, against a seeded 1,325-place file, ten runs — two left
# `places.json` unparseable with `GET /api/places` answering `stored: 0`, and
# the other eight lost one writer's batch while replying `stored: 1925` over a
# file holding 1,326. None of the ten came out right.
#
# A temporary that is renamed into place must carry something unique to the
# writer. The check is textual because the alternative is running every writer
# concurrently, which is `rpi/test_server.py`'s job and costs a server per case;
# this costs nothing and catches the next one at the point it is typed.
for _f, _mark in (('server.js', 'process.pid'), ('rpi/sync.py', 'getpid')):
    _src = open(os.path.join(ROOT, _f), encoding='utf-8').read().splitlines()
    for _i, _line in enumerate(_src, 1):
        # `//` and `#` catch a trailing comment; a continuation line of a `/* */`
        # block starts with `*` and would otherwise be read as code. Both shapes
        # exist in server.js within ten lines of the helper, and both failed
        # this check as prose the first time it ran — which is the check being
        # wrong, not the file.
        _bare = _line.lstrip()
        if _bare.startswith(('*', '/*')):
            continue
        _code = _line.split('//')[0].split('#')[0]
        if '.part' not in _code:
            continue
        ok_('%s:%d builds its temporary a name of its own' % (_f, _i),
            _mark in _code)

# ...and holding.json, the order in the car, is one of the files published that
# way. It was written in place, so a power cut mid-write — this box's ordinary
# way of stopping — left a file cut short, which loadHolding read as nothing
# held. Textual, like the rule above: no line writes holdPath() directly, and
# the one write of it renames its temporary into place.
_hold_direct = [_i for _i, _line in enumerate(_server.splitlines(), 1)
                if re.search(r'writeFile(Sync)?\(\s*holdPath\(\)', _line.split('//')[0])]
eq('holding.json is never written in place, only through a temporary and a rename',
   _hold_direct, [])
ok_('...and setHeld renames its temporary onto it',
    'fs.renameSync(tmp, holdPath());' in _server)

# --- nothing big rides along that the rig cannot use ------------------------
#
# Four Python wheels sat at the root of this repository for a while: 48MB,
# built for x86_64, downloaded to stand up a test harness on some other
# machine and swept into a commit by `git add -A`. The Pi fetched them on every
# pull and could not have installed one. Nothing referred to them, so nothing
# noticed. The pattern is ignored now, and this holds the size, because the
# next accident will have a different extension.
#
# The cap is measured, not chosen: the largest thing the repo legitimately
# carries outside vendor/ is rpi/README.md at 310kB; the smallest wheel that
# was not pure metadata was 625kB. One megabyte sits between them. vendor/ is
# the OCR engine, four files of 3-4MB each, and is exempt by name rather than
# by a cap high enough to let a wheel back in.
ok_('*.whl is ignored, so a harness download cannot be committed',
    is_ignored('anything-1.0-py3-none-any.whl'))
BIG = 1000000
git = shutil.which('git')
tracked = None
if git:
    listing = subprocess.run([git, '-C', ROOT, 'ls-files', '-z'],
                             capture_output=True)
    if listing.returncode == 0:
        tracked = [p for p in listing.stdout.decode('utf-8').split('\0') if p]
if tracked is None:
    print('  (no git here, so what is tracked cannot be sized — skipping)')
else:
    ok_('git listed the files the repo carries', len(tracked) > 20)
    big = [p for p in tracked
           if not p.startswith('vendor/')
           and os.path.exists(os.path.join(ROOT, p))
           and os.path.getsize(os.path.join(ROOT, p)) > BIG]
    ok_('no tracked file outside vendor/ is over %dkB%s' % (
        BIG // 1000, ' (' + ', '.join(big) + ')' if big else ''), not big)
    # The NucBox and the phone are reached over Tailscale, whose addresses
    # are 100.64/10, and the driver's own NucBox address was committed in
    # three places (README, a server.js comment, test_server) and a phone's
    # in three more (rpi/README, gps.py's and scan_pi.py's --help) before this.
    # The docs write 100.x.y.z and the suites ask 127.0.0.1 fakes; a real
    # address in any tracked file is the driver's network in the repo.
    _cgnat = re.compile(r'\b100\.(?:6[4-9]|[7-9]\d|1[01]\d|12[0-7])\.\d{1,3}\.\d{1,3}\b')
    _leaks = []
    for p in tracked:
        fp = os.path.join(ROOT, p)
        if p.startswith('vendor/') or not os.path.isfile(fp) or os.path.getsize(fp) > BIG:
            continue
        with open(fp, 'rb') as fh:
            if _cgnat.search(fh.read().decode('utf-8', 'ignore')):
                _leaks.append(p)
    eq('no tracked file carries a Tailscale address (100.64/10); the docs '
       'write 100.x.y.z', _leaks, [])

    # The places the suites, the corpus and the comments used to name: the
    # metro the rig was built in, its towns, its roads, its ZIPs and its
    # coordinates, all real, all committed (privacy2, 20 Nov 2026). They are
    # invented now; this keeps them out. Held as hashes so this file does not
    # spell what it forbids. That is about not writing them down here, not
    # secrecy: a gazetteer reverses a hash of a town name in a second.
    #
    # Words: sha256 of the lowercased word, or two words joined by a space,
    # first 16 hex digits. Coordinates: every pair of decimal numbers written
    # close together, either way round, snapped to a quarter degree and
    # hashed as "lat,lon" with two places; nine cells cover the metro. The
    # list is modest on purpose: names nobody writes by accident, so an
    # ordinary word never trips it. A hit gives the file and the line, not
    # the name: look at the line.
    import hashlib                                            # noqa: E402
    _GONE_WORDS = {
        '64d7e95f25fafcee', '6aa628b73c9c3060', 'eda0d7917034b973',
        '81ce4d76dd956d02', 'd3ecc5b7fe38ffd3', '4303150a368b1744',
        '80a6af5deee6f267', '744e144d67166c00', '0a6f7b55598783f7',
        'eb0fcb14e75670a6', 'c0bcb8985d4e46a8', '56046694c3d53309',
        'd31a682d79c2bcac', 'fbac49ad6b6973c8', '931d8eb211ec5665',
        'e2447a5ef03f4609', '652be5a0a2711e7c', '220b2fcdd731c7dd',
        '89755f51bb3abda2',
    }
    _GONE_PAIRS = {
        'c6d9bf3ea3936f55', 'be7fcd7a32ea7725', 'ed1c017c1c370046',
        '0ee97b9581cd9633', '97b15571734ec8c8', '03d261a4f9d9db19',
    }
    _GONE_CELLS = {
        '872a5487b5f0afe2', '176a89cb972bc36a', '4ae50fdcd88a1e14',
        'f61af572df08032a', '982d9527b0832ef7', '32945149787dd985',
        '42d8ba1dc95c7fde', 'cd814efc1b7ea55a', 'e7f4316741c71009',
    }

    def _h(s):
        return hashlib.sha256(s.encode('utf-8')).hexdigest()[:16]

    def _cell(lat, lon):
        if abs(lat) > 90 or abs(lon) > 180:
            return None
        return _h('%.2f,%.2f' % (round(lat * 4) / 4, round(lon * 4) / 4))

    _num = re.compile(r'-?\d{1,3}\.\d+')
    _gone = []
    for p in tracked:
        fp = os.path.join(ROOT, p)
        if p.startswith('vendor/') or not os.path.isfile(fp) or os.path.getsize(fp) > BIG:
            continue
        with open(fp, 'rb') as fh:
            text = fh.read().decode('utf-8', 'ignore')
        for n, line in enumerate(text.split('\n'), 1):
            # "\n" inside a string is a line break to a reader, not an "n".
            toks = re.findall(r'[a-z]+|\d+', line.replace('\\n', ' ').lower())
            hit = any(_h(t) in _GONE_WORDS for t in toks) or any(
                _h(a + ' ' + b) in _GONE_PAIRS for a, b in zip(toks, toks[1:]))
            if not hit:
                nums = [(m.start(), m.end(), float(m.group(0))) for m in _num.finditer(line)]
                for (s0, e0, a), (s1, e1, b) in zip(nums, nums[1:]):
                    if s1 - e0 <= 24 and (_cell(a, b) in _GONE_CELLS
                                          or _cell(b, a) in _GONE_CELLS):
                        hit = True
                        break
            if hit:
                _gone.append('%s:%d' % (p, n))
    eq('no tracked file names a place of the metro the suites used to use, '
       'or a coordinate in it (hashed list; look at the line)', _gone[:20], [])

# --- a map opens on what the page holds, never on a written place -----------
#
# journal.html, live.html and map.html each opened Leaflet on the same metro,
# written as a literal: the owner's, and wrong for any other driver. They open
# on a fix or the pins (MV.openingView) and, with nothing, on the neutral view,
# which is the one coordinate a shipped page may write. Any Leaflet call handed
# a literal position, or a `center:` written as numbers, is that again.
_neutral = 'center: [39.8, -98.6]'
_mapcall = re.compile(r'\b(?:setView|panTo|flyTo|latLng|setLatLng|fitBounds)\(\s*\[\s*\[?\s*-?\d')
_centre = re.compile(r'\bcenter\s*:\s*\[\s*-?\d')
_shipped = sorted(glob.glob(os.path.join(ROOT, '*.html')) + glob.glob(os.path.join(ROOT, '*.js'))
                  + glob.glob(os.path.join(ROOT, 'lite', '*.html'))
                  + glob.glob(os.path.join(ROOT, 'lite', '*.js')))
_written = []
for fp in _shipped:
    src = open(fp, encoding='utf-8').read()
    for n, line in enumerate(src.split('\n'), 1):
        if _mapcall.search(line) or (_centre.search(line) and _neutral not in line):
            _written.append('%s:%d' % (os.path.relpath(fp, ROOT), n))
ok_('there are shipped pages and scripts to read (%d)' % len(_shipped), len(_shipped) > 10)
eq('no map in a shipped page opens on, pans to or fits a written coordinate',
   _written, [])
_mv = open(os.path.join(ROOT, 'map-view.js'), encoding='utf-8').read()
eq('the neutral view is written once, in map-view.js',
   sum(open(fp, encoding='utf-8').read().count('39.8, -98.6') for fp in _shipped), 1)
ok_('...and it is the one MV.openingView falls back on',
    'var NEUTRAL_VIEW = { ' + _neutral + ', zoom: 4 };' in _mv)
for _page in ('journal.html', 'live.html', 'map.html'):
    _src = open(os.path.join(ROOT, _page), encoding='utf-8').read()
    ok_('%s opens its map through MV.openingView' % _page, 'MV.openingView(' in _src)

# The NucBox's Nominatim, as the README tells the driver to start it, is the
# command the driver ran: with --shm-size=1g, which the README first left out
# (Docker's 64 MB of shared memory is not enough for PostgreSQL's import).
_readme = open(os.path.join(ROOT, 'README.md'), encoding='utf-8').read()
_nom = [c for c in re.findall(r'docker run[^\n]*', _readme.replace('\\\n', ' '))
        if 'mediagis/nominatim' in c]
ok_("the README's Nominatim command carries --shm-size=1g, as the driver ran it (%d)"
    % len(_nom), _nom and all('--shm-size=1g' in c for c in _nom))

# --- the quick JavaScript pass runs every JavaScript suite -------------------
#
# `npm run test:js` named three of the four suites, so the stacking advice
# was tested only by the ten-minute `npm test`. Either every tests/*.test.js
# is named, or the script globs them.
import json                                                   # noqa: E402
scripts = json.load(open(os.path.join(ROOT, 'package.json'))).get('scripts', {})
quick = scripts.get('test:js', '')
suites = sorted(os.path.basename(p) for p in glob.glob(os.path.join(ROOT, 'tests', '*.test.js')))
ok_('there are JavaScript suites to run', len(suites) >= 3)
ok_('npm run test:js runs every one of them (%r)' % quick[:60],
    'tests/*.test.js' in quick or all(name in quick for name in suites))

# --- two figures may not wear the same words -------------------------------
#
# The offers page said "16 of them, 22.1 hours in total, not one shift" and,
# one element below it, "across 16 separate runs of scanning, 26.8 hours in
# total". The same runs and the same offers, 21% apart, because the second one
# carries each run on to the end of the last trip taken in it and the first
# stops at the last card seen. Both are right; neither said which question it
# was answering, and they are never on screen apart.
#
# A static check because reproducing the clash needs a fixture large enough to
# reach a recommendation, and the fault is not in the arithmetic — it is in two
# strings. The rule is narrow and literal: a phrase this ambiguous may appear
# once per page, or not at all. Measured across the four real exports that
# reach a recommendation, the gap ran +12%, +15%, +21%, +22%, always the same
# way round.
AMBIGUOUS = ['hours in total']
for page in ('journal.html', 'live.html', 'index.html', 'scan.html'):
    text = open(os.path.join(ROOT, page)).read()
    # Comments explain the trap and have to be allowed to quote it, or the
    # check would forbid writing down why it exists.
    code = re.sub(r'/\*.*?\*/', '', text, flags=re.S)
    code = re.sub(r'(?m)^\s*//.*$', '', code)
    for phrase in AMBIGUOUS:
        seen = code.count(phrase)
        ok_('%s says %r at most once, so two spans cannot share one wording '
            '(%d)' % (page, phrase, seen), seen <= 1)

# --- the two readers' shared numbers ------------------------------------------
#
# offer-parser.js and rpi/offer_parser.py are one rule with two
# implementations, held to one corpus — and a corpus can only see what it can
# make the two disagree ABOUT. A cap on how many places a card may hold is not
# one of those: reaching it needs a card with five, which no fixture has, so
# both ports could cap at different numbers and every check would pass.
#
# It is not a display cap either. journal.py:content_of folds the places tuple
# into the fingerprint that decides whether a new reading SUPERSEDES an older
# one, so a rig keeping five and a phone keeping four make two fingerprints for
# the same physical card, and it stops being recognised as the same card.
#
# Read out of the two files rather than imported, because the point is that the
# NUMBERS agree, and importing one of them would only prove it agrees with
# itself. MAX_PLACES was a bare `4` at the end of findPlaces on the JS side
# when this was written, which is how it came to be worth checking.
_js = open(os.path.join(ROOT, 'offer-parser.js')).read()
_py = open(os.path.join(ROOT, 'rpi', 'offer_parser.py')).read()
for _name in ('MAX_PLACE', 'MAX_PLACES', 'SANE_RATE', 'SANE_MPH', 'MAX_MPH',
              'UNREADABLE_MPH', 'SANE_RATE_OVER_MINUTES'):
    _j = re.search(r'\bvar\s+%s\s*=\s*([0-9.]+)\s*;' % _name, _js)
    _p = re.search(r'(?m)^%s\s*=\s*([0-9.]+)\s*$' % _name, _py)
    ok_('%s is a named constant in the JavaScript reader' % _name, _j is not None)
    ok_('...and in the Python one', _p is not None)
    if _j and _p:
        eq('...and the two agree about it (js %s, py %s)'
           % (_j.group(1), _p.group(1)),
           float(_j.group(1)), float(_p.group(1)))

# ...and the same for the one number the PHONE has to keep in step with the
# rig: how much of a reading is stored. journal-client.js and rpi/journal.py
# write the same column of the same append-only file, and the phone's copy was
# not a different number but no number at all — so a frame whose crop took in
# the screen behind the card stored 600 characters from the rig and 1,998 from
# the phone. A second copy of a constant is normally what this project refuses;
# these two ends cannot import from each other, so the copy is held here
# instead.
_jc = open(os.path.join(ROOT, 'journal-client.js')).read()
_jt = re.search(r'\bvar\s+TEXT_KEPT\s*=\s*([0-9]+)\s*;', _jc)
_pt = re.search(r'(?m)^TEXT_KEPT\s*=\s*([0-9]+)\s*$', open(
    os.path.join(ROOT, 'rpi', 'journal.py')).read())
ok_('TEXT_KEPT is a named constant in the browser journal client', _jt is not None)
ok_('...and in the rig\'s', _pt is not None)
if _jt and _pt:
    eq('...and the two agree about it (js %s, py %s)' % (_jt.group(1), _pt.group(1)),
       int(_jt.group(1)), int(_pt.group(1)))
# Both ends store the reading the reader gave, not the flattened form. The
# phone stored `parsed.text` — flattening is irreversible, and journal.html
# renders this column in a <pre> whose whole job is the line breaks it threw
# away.
ok_('the browser row keeps the raw reading, not the flattened one',
    'parsed.rawText || parsed.text' in _jc)
ok_('...and caps it', 'slice(0, TEXT_KEPT)' in _jc)

# ...and the same for the one number the DRIVING SCREEN has to keep in step
# with the library. `advice.js` holds DAY_STARTS_AT and `journal.html` and
# `map.html` read it from there; `live.html` writes its own `4` out, and that
# second copy is deliberate — the panel does not load advice.js at all, because
# it has to come up from the service worker with no network and pulling a
# library in for one integer would be paying for that at the worst moment.
#
# What the copy costs is that the two can come apart, and the failure is
# silent and expensive: the day boundary decides which offers belong to
# tonight, so a panel at 4 and a journal at 3 would print two different
# takings for the same shift with neither able to say which was the shift.
# That is the same fault this file's MAX_PLACES and TEXT_KEPT checks exist
# for, arriving through a copy this project has decided to keep. So the copy
# is allowed and the DRIFT is not.
#
# Read out of the two files rather than imported, because the point is that
# the numbers agree and importing one of them would only prove it agrees with
# itself.
_adv = open(os.path.join(ROOT, 'advice.js')).read()
_live = open(os.path.join(ROOT, 'live.html')).read()
_ad = re.search(r'\bvar\s+DAY_STARTS_AT\s*=\s*([0-9]+)\s*;', _adv)
_lv = re.search(r'\bvar\s+DAY_STARTS_AT\s*=\s*([0-9]+)\s*;', _live)
ok_('DAY_STARTS_AT is a named constant in the advice library', _ad is not None)
ok_('...and in the driving screen, which cannot import it', _lv is not None)
if _ad and _lv:
    eq('...and the two agree about when a driver\'s day starts '
       '(advice %s, panel %s)' % (_ad.group(1), _lv.group(1)),
       int(_ad.group(1)), int(_lv.group(1)))
# ...and the same for how long a card stays "the one on the screen": the panel
# stops treating a verdict as the card in front of the driver at READ_STALE_MS,
# and server.js files a customer's place popup onto the card being screened
# only while the card was read that recently (POPUP_CARD_MS). One question, two
# files that cannot import each other: the copy is allowed and the drift is not.
_srv_src = open(os.path.join(ROOT, 'server.js')).read()
_pc = re.search(r'\bvar\s+POPUP_CARD_MS\s*=\s*([0-9]+)\s*;', _srv_src)
_rs = re.search(r'\bvar\s+READ_STALE_MS\s*=\s*([0-9]+)\s*;', _live)
ok_('POPUP_CARD_MS is a named constant in the server', _pc is not None)
ok_('...and READ_STALE_MS in the driving screen', _rs is not None)
if _pc and _rs:
    eq('...and the two agree about how long a card is the one on the screen '
       '(server %s, panel %s)' % (_pc.group(1), _rs.group(1)),
       int(_pc.group(1)), int(_rs.group(1)))
# And the pages that CAN import it still do, rather than quietly growing a
# third copy. `var DAY_STARTS_AT = 4` in either of these would pass the check
# above and be exactly the drift it is written to stop.
for _page in ('journal.html', 'map.html'):
    _src = open(os.path.join(ROOT, _page)).read()
    ok_('%s asks advice.js for the day boundary' % _page,
        'Advice.DAY_STARTS_AT' in _src)
    ok_('...and keeps no copy of its own', not re.search(
        r'\bvar\s+DAY_STARTS_AT\s*=\s*[0-9]', _src))

# ...and the same for how big the journal gets, which is a number in prose
# rather than in code, and drifted the way prose does. Twenty-one places gave
# it, with six figures between them and none measured — a year was "a few
# megabytes", "single-digit megabytes", 19MB, 20MB or 68MB depending on the
# file, and a shift was 50kB — while the one real measurement, 2.8 rows an
# offer and 5.7MB a week, sat in a comment in test_sync.py. The 68MB already
# sat past the 64MB cap it was being used to reason about, and the roll's own
# warning called a season of ordinary driving a bug on the strength of the
# smallest of them.
#
# `journal.WEEK_BYTES` holds the measurement now, and every other place quotes
# it as "5.7MB a week" beside that name, so a reader can find where it came
# from. What is held here is that every such quotation agrees with the
# constant, points at it, and that the retired wording has not come back.
# AUDITS.md and the AUDITS-DONE files are left out: they are a ledger of what was
# found, and quote the old figures on purpose.
_jr_src = open(os.path.join(ROOT, 'rpi', 'journal.py')).read()
_wb = re.search(r'(?m)^WEEK_BYTES\s*=\s*([0-9_]+)\s*$', _jr_src)
ok_('WEEK_BYTES is a named constant in the journal', _wb is not None)
_prose = {}
for _dir, _subdirs, _names in os.walk(ROOT):
    _subdirs[:] = [d for d in _subdirs
                   if d not in ('.git', 'node_modules', 'vendor', '.claude')]
    for _name in _names:
        if not _name.endswith(('.py', '.js', '.html', '.md', '.sh', '.css')):
            continue
        _rel = os.path.relpath(os.path.join(_dir, _name), ROOT)
        if _rel == 'AUDITS.md' or re.match(r'AUDITS-DONE(-\d+)?\.md$', _rel) \
                or _rel == os.path.join('rpi', 'test_lint.py'):
            continue
        with open(os.path.join(_dir, _name), encoding='utf-8',
                  errors='replace') as _fh:
            _prose[_rel] = _fh.read()
# Across a comment's line break as well: "5.7MB\n  // a week" is still a
# quotation, and a pattern that stopped at the newline missed one in server.js.
# And in the other ways a week is written: this once needed the digits hard
# against "MB" and the word "a", so "5.2 MB a week", "5.2MB per week" and
# "5.2MB/week" all drifted past it unread.
_WEEK_QUOTE = (r'(\d+(?:\.\d+)?)\s*(?:MB|megabytes?)'
               r'(?:[\s/*#]+(?:a|per|each|every)[\s/*#]+|\s*/\s*)week')
if _wb:
    _week_mb = round(int(_wb.group(1).replace('_', '')) / 1e6, 1)
    _quotes = [(_rel, _m) for _rel, _src in sorted(_prose.items())
               for _m in re.finditer(_WEEK_QUOTE, _src)]
    # More than a handful, or every check below passes on nothing.
    ok_('the journal\'s size is quoted where it is argued with (%d places)'
        % len(_quotes), len(_quotes) >= 10)
    _wrong = ['%s says %sMB' % (_rel, _m.group(1)) for _rel, _m in _quotes
              if float(_m.group(1)) != _week_mb]
    ok_('...and every quotation is WEEK_BYTES\' %.1fMB a week%s'
        % (_week_mb, ' (' + '; '.join(_wrong) + ')' if _wrong else ''),
        not _wrong)
    # Within a few lines of the figure, so the reader who doubts it has a name
    # to look up rather than a number to take on trust.
    _unsourced = ['%s:%d' % (_rel, _prose[_rel].count('\n', 0, _m.start()) + 1)
                  for _rel, _m in _quotes
                  if 'WEEK_BYTES' not in _prose[_rel][
                      max(0, _m.start() - 300):_m.end() + 300]]
    ok_('...and each one names WEEK_BYTES beside it%s'
        % (' (not ' + ', '.join(_unsourced) + ')' if _unsourced else ''),
        not _unsourced)
# The retired wording, by its own shapes. A yearly figure is refused outright
# rather than checked against 52 weeks: every one on file was the fault, and a
# second unit is a second number to keep in step.
_RETIRED = (
    (r'\d+(?:\.\d+)?\s*MB[\s/*#]+a[\s/*#]+year', 'a size a year in MB'),
    (r'megabytes[\s/*#]+(?:a|over[\s/*#]+a)[\s/*#]+year', 'megabytes a year'),
    (r'year of driving[^.\n]{0,30}\d|MB on a year of driving',
     'a year of driving in rows or MB'),
    (r"shift's offers are about", 'a shift in kB'),
)
for _pat, _what in _RETIRED:
    _back = sorted(_rel for _rel, _src in _prose.items() if re.search(_pat, _src))
    ok_('no file gives the journal as %s any more%s'
        % (_what, ' (' + ', '.join(_back) + ')' if _back else ''), not _back)
# ...and how often it rolls, which is the same figure divided into the cap and
# was answered three ways once the week was measured: "four a year" in sync.py,
# "about four" in test_sync.py, "four or five" in journal.py and rpi/README.md.
# 52 weeks over the cap's 11.7 is 4.43 at the floor, and the real rate is
# higher, so the one true wording is a lower bound: "at least four".
_ROLLS = (r'(?<!at least )\bfour(?:[\s/*#]+or[\s/*#]+five)?(?:[\s/*#]+rolls)?'
          r'[\s/*#]+a[\s/*#]+year|rolls[\s/*#]+four[\s/*#]+or[\s/*#]+five'
          r'|about[\s/*#]+four[\s/*#]+rolls')
_rolls_back = sorted(_rel for _rel, _src in _prose.items()
                     if re.search(_ROLLS, _src))
ok_('no file gives the rolls a year as anything but "at least four"%s'
    % (' (' + ', '.join(_rolls_back) + ')' if _rolls_back else ''),
    not _rolls_back)

# ...and how long a third of the live file takes to parse, which three pages and
# rpi/README.md gave as the 150-265ms a desktop took over a 20MB file of fifty
# thousand short rows — about 400 bytes a row, where the real week's average
# 1,752, so a quarter as many rows per byte. That figure may be quoted only as
# what it was: within reach of the words that say what file it timed.
_bench = ['%s:%d' % (_rel, _src.count('\n', 0, _m.start()) + 1)
          for _rel, _src in sorted(_prose.items())
          for _m in re.finditer(r'150-265\s*ms', _src)
          if 'fifty thousand' not in _src[max(0, _m.start() - 300):_m.end() + 300]]
ok_('no file gives the fifty-thousand-row benchmark as a real journal\'s parse%s'
    % (' (' + ', '.join(_bench) + ')' if _bench else ''), not _bench)

# --- what a driver STARTS from, in the three places that seed it ------------
#
# Two questions that look like one, and rpi/calibrate.py states the difference
# where the answer lives: `offer_parser.DEFAULT_SETTINGS` has costPerMile 0 and
# means "nobody has told me what this car costs, so do not invent a deduction";
# `SEED_SETTINGS` is "what should a driver start from" and says 0.30. That file
# already records the two being confused once — "written out by hand in three
# places, one of which was a diagnostic that hardcoded 0.30 while the parser it
# was diagnosing used 0" — and the browsers were the fourth and fifth, both
# seeding a driver at the parser's refusal.
#
# What it cost, measured on the owner's week, every row of which the rig scored
# at 0.30: re-scored at 0, 182 of 1,157 offers (15.7%) come out a green ACCEPT
# the rig would not have shown green, median $6.80/hr over, and 202 more soften
# from PASS to CLOSE CALL. A wrong number on a screen the driver acts on, which
# is this project's first fault class, on the two surfaces that have no
# calibrate step to correct them.
#
# Held here because the three cannot import from each other, which is the same
# reason TEXT_KEPT and DAY_STARTS_AT are held here. The parser's own 0 is
# asserted too: it is not a stale copy of the seed, it is the other answer, and
# a well-meaning edit making all four agree would delete the distinction.
_cal = open(os.path.join(ROOT, 'rpi', 'calibrate.py')).read()
_seed = re.search(r"SEED_SETTINGS\s*=\s*\{[^}]*'costPerMile'\s*:\s*([0-9.]+)", _cal, re.S)
_parser_default = re.search(
    r"(?m)^DEFAULT_SETTINGS\s*=\s*\{[^}]*'costPerMile'\s*:\s*([0-9.]+)", _py, re.S)
ok_('the rig has a seed for what a mile costs', _seed is not None)
ok_('...and the parser has its own, separate, refusal', _parser_default is not None)
if _seed and _parser_default:
    eq('the parser still refuses to invent a deduction',
       float(_parser_default.group(1)), 0.0)
    ok_('...and the seed is not that refusal (%s)' % _seed.group(1),
        float(_seed.group(1)) > 0)
    for _file in ('ui.js', 'scan.js'):
        _src = open(os.path.join(ROOT, _file)).read()
        _b = re.search(r'\bvar\s+DEFAULTS\s*=\s*\{.*?\}', _src, re.S)
        ok_('%s has a DEFAULTS block' % _file, _b is not None)
        if not _b:
            continue
        _c = re.search(r'costPerMile\s*:\s*([0-9.]+)', _b.group(0))
        ok_('...naming what a mile costs', _c is not None)
        if _c:
            eq('...and seeding it from the same place the rig does (%s %s)'
               % (_file, _c.group(1)), float(_c.group(1)), float(_seed.group(1)))

# --- the two hand-written approach checks stay in step ---------------------
#
# laid_out_approach's `isTotal` refusal shows only in `legDetail[].isApproach`,
# and the shared corpus cannot carry it: tests/corpus.test.js compares a `parse`
# expectation with `got === want`, which is false for every list, so a case
# naming one passes on the Python side and fails on the JavaScript side. The
# check therefore lives twice, hand-written, once in each port's own suite --
# and two copies of a check drift exactly the way two copies of a constant do.
# What is held here is the CARD, because the card is the whole test: change it
# in one place and the other port is checking a different shape.
_tp = open(os.path.join(ROOT, 'rpi', 'test_parser.py')).read()
_tj = open(os.path.join(ROOT, 'tests', 'parser.test.js')).read()
_card = 'Little Caesars (3372 Belvan Rd)'
ok_('the two-delivery-card check exists on the Python side',
    'a total leg is never marked the approach' in _tp)
ok_('...and on the JavaScript side',
    'a total leg is never marked the approach' in _tj)
ok_('...and both use the same card (python)', _card in _tp)
ok_('...and both use the same card (javascript)', _card in _tj)

# --- the shared corpus cannot compare a list in `parse` or `rate` ----------
#
# tests/corpus.test.js's eq() is `got === want` outside the numeric case, so a
# `parse` or `rate` expectation holding a list or an object is true in Python
# and false in JavaScript for every input -- a case that cannot pass on one
# port and cannot fail on the other, which is two of this project's fault
# classes at once. The `places`, `ends` and `toPickup` sections have their own
# runners with sameList, and those are the sections a list belongs in.
# One check, not one per expectation: this is a single invariant about the
# corpus, and 560 green lines saying so would bury the rest of this file.
_cases = json.loads(open(os.path.join(ROOT, 'tests', 'fixtures', 'cases.json')).read())
_listy = ['%s / %s / %s' % (_sec, _c['name'][:40], _k)
          for _sec in ('parse', 'rate')
          for _c in _cases.get(_sec, [])
          for _k, _v in _c['expect'].items()
          if isinstance(_v, (list, dict))]
eq('every `parse` and `rate` expectation is a scalar both runners compare',
   _listy, [])

# --- one rule for which end of a job is which -------------------------------
#
# `places` is the accumulator's union of every name every frame read, in the
# order the FRAMES arrived. Joining it with an arrow draws a journey out of
# arrival order. The two-ends fix gave `pickup` and `dropoff` the real order
# and deliberately left the list alone, so three surfaces went on claiming one
# the list has not got: the driving panel's address row and the offers page's
# log and detail rows — while the SAME page's detail sheet already drew
# `[pickup, dropoff]`. Measured over the owner's week: 12 of 1,166 readings
# drew the arrow backwards and 182 drew a three- or four-stop chain for a job
# with two ends.
#
# MV.ends is the one rule now. This check is not about the arrow character: it
# is that no page works the answer out for itself again, which is how the four
# copies drifted in the first place.
for _page in ('live.html', 'journal.html'):
    _src = open(os.path.join(ROOT, _page), encoding='utf-8').read()
    for _shape in ('places.join', 'places && r.places.length'):
        ok_('%s asks MV.ends rather than reading `places` itself (%s)'
            % (_page, _shape), _shape not in _src)
# ...and the page asks it rather than working the answer out again. The sheet
# on the offers page is the one place that legitimately builds its own pair —
# it draws two points to map, whichever way each end was learned, where "Where"
# is what the CARD printed — so this checks the rule is ASKED, not that the
# pair never appears.
ok_('journal.html asks the shared rule for the two ends',
    'mv.ends(' in open(os.path.join(ROOT, 'journal.html'), encoding='utf-8').read())
ok_('live.html asks it too',
    'MV.ends(' in open(os.path.join(ROOT, 'live.html'), encoding='utf-8').read())

# --- ...and one rule for "this cannot be right" ------------------------------
#
# map.html draws a pair with a stray end as a red dashed line captioned "This
# cannot be right". Three readers decided that separately and two disagreed:
# render() and the sidebar's heading tested `impossible || fromStray ||
# toStray`, while placeAll's `drawn` — the figure in the status line under the
# same map — tested only `impossible`, so the line said a pair was drawn end to
# end while it sat on screen in red accusing itself. MV.accused is the rule.
#
# Checked as "the page asks", the same way as above, because the numbers
# themselves are covered by tests/mapview.test.js and what rots here is a
# reader quietly growing its own copy of the test.
_map_html = open(os.path.join(ROOT, 'map.html'), encoding='utf-8').read()
# Both readers, named separately: one of them quietly reverting to
# `p.impossible` while the other still asks is the shape this whole entry is
# about, and "the file mentions MV.accused somewhere" cannot see it.
ok_('the line map.html draws asks the shared rule',
    'var bad = MV.accused(p);' in _map_html)
ok_('...and so does the count in its sidebar',
    '!MV.accused(p)' in _map_html)
ok_('...and neither keeps a copy of the test beside the one it asks',
    'p.fromStray || p.toStray' not in _map_html)
# `impossible` on its own is a different question and map.html still asks it
# once, for the section that lists the pairs whose stated distance the straight
# line contradicts. Once — a second reader of it is a reader that stopped
# asking MV.accused.
ok_('...and `impossible` is read only by the section that is about it',
    _map_html.count('p.impossible') == 1)

# --- one rule for rounding to two places --------------------------------
#
# rpi/offer_parser.py has round2(), whose docstring is "rounded the way the
# JavaScript rounds" - Python's own round() takes a half to the nearest EVEN
# digit, 2.675 to 2.67, where Math.round gives 2.68 - and the shared corpus
# has nine cases pinning that agreement.
#
# Those nine were checking an expression WRITTEN IN THE TEST FILE. The Python
# runner called P.round2, a real call into the module under test; the
# JavaScript runner evaluated `Math.round(value * 100) / 100` itself, a third
# copy of a rule offer-parser.js had two of. Either of those two could have
# been changed with all nine still passing.
#
# The rule is offer-parser.js's round2 now. This asks that nobody writes it
# out beside the one they could call - the check the mutation could not make,
# since an inlined copy behaves identically until the day it does not.
_op_js = open(os.path.join(ROOT, 'offer-parser.js'), encoding='utf-8').read()
ok_('offer-parser.js rounds to two places in one place',
    len(re.findall(r'Math\.round\([^)]*\* 100\)\s*/\s*100', _op_js)) == 1)
ok_('...and the shared corpus asks that function rather than restating it',
    'P.round2(' in open(os.path.join(ROOT, 'tests/corpus.test.js'),
                        encoding='utf-8').read())

# --- every suite is in the README's list of them -----------------------------
#
# rpi/README.md lists each suite with the number of checks it runs, and
# SCANNING.md lists four of them again. Measured against a real run, 24 of the
# 36 rows were stale and the two documents disagreed with each other:
# corpus.test.js was 720 in one and 681 in the other against 793 actual,
# test_layout.py said 429 against 795, test_lint.py said 59 against its own
# real figure. And rpi/test_gps.py was in neither, so a whole suite had no
# entry at all.
#
# The counts cannot be checked here without running everything, which is what
# tools/test.sh is for. What CAN be checked is that no suite is missing from
# the list, which is the half that goes wrong silently - a new suite is added,
# nobody writes the row, and nothing ever says so.
_readme_rpi = open(os.path.join(ROOT, 'rpi/README.md'), encoding='utf-8').read()
for _suite in sorted(f for f in os.listdir(os.path.join(ROOT, 'rpi'))
                     if f.startswith('test_') and f.endswith('.py')):
    ok_("rpi/README.md lists %s" % _suite, _suite in _readme_rpi)
for _suite in sorted(f for f in os.listdir(os.path.join(ROOT, 'tests'))
                     if f.endswith('.test.js')):
    ok_("rpi/README.md lists tests/%s" % _suite, _suite in _readme_rpi)

# ...and every page the rig serves has a row in the "Where is what" table at the
# front of it. The README was 9,835 lines with no contents, and the navigation
# review (Dec 2026) found that how shift.html, snaps.html, map.html or the route
# view are reached was written down only inside the stories, so finding a page
# meant grepping for it. The table is the map in front of them, and a map that
# leaves out the newest page is the same rot as the suite list above: nobody
# writes the row, and nothing says so. The pages are the shell's own (sw.js
# ASSETS, which every page the rig serves has to be in to open offline) plus
# lite's card, which a lite rig serves at `/` and no phone keeps.
_assets = re.search(r'var ASSETS = \[(.*?)\];',
                    open(os.path.join(ROOT, 'sw.js'), encoding='utf-8').read(), re.S)
_served = sorted(set(re.findall(r"'([^'/]+\.html)'",
                                re.sub(r'//[^\n]*', '', _assets.group(1)) if _assets else ''))
                 | {'lite/lite.html'})
ok_("sw.js's ASSETS was found and lists the pages (%d)" % len(_served), len(_served) >= 8)
_where = re.search(r'(?ms)^## Where is what\n(.*?)(?=^## )', _readme_rpi)
ok_('rpi/README.md opens with a Where is what table', bool(_where))
_first_cells = [_row.split('|')[1] for _row in (_where.group(1) if _where else '').splitlines()
                if _row.startswith('|') and _row.count('|') > 2]
for _page in _served:
    ok_("rpi/README.md's Where is what has a row for %s" % _page,
        any(('`%s`' % _page) in _cell for _cell in _first_cells))

# ...and that the runner names the CLOCK the suites are read on.
#
# Six suites read the local clock — `blockOf` buckets by hour, the 4am day
# boundary, every "took 3 for $48" day header — and the runner named no zone, so
# they answered in whichever one the machine was in. The machine was UTC and the
# driver is at UTC-4. Measured: `TZ=America/New_York node tests/advice.test.js`
# gave "409 passed, 1 FAILED" while the same file in the container said all 410
# passed, on an assertion that wanted UTC's answer to a local-clock question.
# Every claim this project has made about being green was made in a zone the rig
# does not run in, and nothing could have said so.
#
# Checked as text, not by running the script: a check that had to execute
# tools/test.sh to find out would be the 15-minute suite inside the 5-second one.
_runner = open(os.path.join(ROOT, 'tools/test.sh'), encoding='utf-8').read()
_tz_line = re.search(r'^export TZ=.*$', _runner, re.M)
ok_('tools/test.sh names the clock its suites are read on', _tz_line is not None)
# ...and names the driver's own zone ON THAT LINE. Written first as
# `'America/New_York' in _runner`, which the paragraph of comment above the
# export also satisfies — so exporting TZ=UTC passed it while reinstating the
# exact fault. A check a comment can satisfy is a check that cannot fail.
ok_('...and it is the zone the rig runs in, on the line that sets it (%r)'
    % (_tz_line.group(0) if _tz_line else None),
    _tz_line is not None and 'America/New_York' in _tz_line.group(0))

# ...and that the suites which cannot share the machine never do.
#
# tools/test.sh runs most suites in a pool, several at once, and a named few
# alone before it (ALONE there): the ones whose verdict is a budget on wall
# time, which a busy machine fails for them, and the ones that read the whole
# tree while another suite might be writing in it. A suite that times its own
# work with perf_counter, process.hrtime or performance.now is the first kind
# by construction, so it is held here by that and not by memory: one left off
# the list passes alone and fails only on the day the pool is busy beside it,
# which is a failure nobody can reproduce. And every name the two lists give is
# a suite that exists, since a renamed suite drops out of ALONE without a word
# and into the pool.
_lane = {}
for _var in ('ALONE', 'LONGEST'):
    _m = re.search(r'^%s="([^"]*)"' % _var, _runner, re.M)
    _lane[_var] = set(_m.group(1).split()) if _m else set()
_suite_paths = {os.path.basename(_p): _p for _p in
                glob.glob(os.path.join(ROOT, 'rpi', 'test_*.py'))
                + glob.glob(os.path.join(ROOT, 'tools', 'test_*.py'))
                + glob.glob(os.path.join(ROOT, 'tests', '*.test.js'))}
_self_timed = sorted(_n for _n, _p in _suite_paths.items()
                     if _n != 'test_lint.py'    # this file, which names the pattern
                     and re.search(r'perf_counter|process\.hrtime|performance\.now',
                                   open(_p, encoding='utf-8').read()))
ok_('tools/test.sh has a lane of suites that run alone (ALONE)', _lane['ALONE'])
eq('every suite that times its own work runs alone in tools/test.sh',
   sorted(set(_self_timed) - _lane['ALONE']), [])
eq('...and ALONE and LONGEST name only suites that exist',
   sorted((_lane['ALONE'] | _lane['LONGEST']) - set(_suite_paths)), [])
# ...and each suite has a temporary directory of its own: test_server holds that
# the gold reader leaves no uberscan-gold-* file in the temporary folder, which
# a server another suite started could have written in the same second.
ok_('tools/test.sh gives each suite its own TMPDIR',
    re.search(r'^\s*export TMPDIR="\$dir/tmp"', _runner, re.M))
# ...and counts the machine's cores, not the OMP_THREAD_LIMIT=1 it exports for
# tesseract, which GNU nproc obeys: a bare `nproc` made the pool one wide.
_jobs_line = re.search(r'^JOBS=.*$', _runner, re.M)
ok_('...and sizes its pool by cores, with OMP_THREAD_LIMIT out of nproc\'s way (%r)'
    % (_jobs_line.group(0) if _jobs_line else None),
    _jobs_line is not None and 'nproc' in _jobs_line.group(0)
    and '-u OMP_THREAD_LIMIT' in _jobs_line.group(0))

# --- every screen names every reason a verdict can be withheld for ---------
#
# rate() can refuse to price a card for six reasons, and SEVEN surfaces turn
# that into words: the Pi's panel and its voice, the driving view's label and
# its voice, the phone scanner, and the keypad's label and its refusal toast.
# Each held its own table, and each was missing a DIFFERENT entry — the panel
# had no `leg`, the voice had no `rate`, `leg` or `screen`, the driving view
# and the phone had no `screen`, the phone had no `leg` either, and the keypad
# had no `rate`. So one card was named on one screen and "READ AGAIN" on the
# next, and scan_pi's own comment records the project fixing exactly this drift
# once already, for `rate`, and leaving four copies behind.
#
# The WORDS are deliberately not shared: a 480x320 hat, an 800x480 panel, a
# phone, a keypad and a voice each need their own. The LIST is, and this is
# where it is enforced.
import offer_parser as _OP_L

_REASONS = set(_OP_L.DOUBT_REASONS)

# First, that the list is what the parser can actually produce. A seventh
# reason added to doubt() or rate() and not to the list would make every check
# below pass while the screens went on falling through to READ AGAIN.
_py_src = open(os.path.join(ROOT, 'rpi/offer_parser.py'), encoding='utf-8').read()
_doubt_body = _py_src[_py_src.index('\ndef doubt('):]
_doubt_body = _doubt_body[:_doubt_body.index('\ndef ', 1)]
_produced = set(re.findall(r"return '([a-z]+)'", _doubt_body))
_produced |= set(re.findall(r"^\s+why = '([a-z]+)'", _py_src, re.M))
eq('DOUBT_REASONS is what doubt() and rate() can return',
   sorted(_produced), sorted(_REASONS))

# ...and that the two ports agree about it, the way they agree about
# everything else the shared corpus holds them to.
_js_src = open(os.path.join(ROOT, 'offer-parser.js'), encoding='utf-8').read()
for _name in ('DOUBT_REASONS', 'TYPED_DOUBT_REASONS'):
    _js_list = re.search(r'var %s = \[(.*?)\];' % _name, _js_src, re.S)
    eq('offer-parser.js %s matches the Python' % _name,
       sorted(re.findall(r"'([a-z]+)'", _js_list.group(1))) if _js_list else None,
       sorted(getattr(_OP_L, _name)))

# The four surfaces that read a real card, each of which can meet all six.
#
# Matched inside the table itself rather than anywhere in the file: `leg` and
# `screen` appear in prose all over scan_pi.py, and a check that greps the
# whole file would pass on a comment.
_TABLES = [
    ('the Pi\'s panel', 'rpi/scan_pi.py', r'DOUBT_LABELS = \{(.*?)\n\n', _REASONS),
    ('the Pi\'s voice', 'rpi/scan_pi.py',
     r"if rate\['state'\] == 'doubt':(.*?)\n\n", _REASONS),
    # Written through setText there (a write that lands only when it changes).
    ('the driving screen', 'live.html',
     r"setText\(el\.verdictLabel,\s*\{(.*?)\}\[r\.doubt\]", _REASONS),
    ('what the rig says out loud', 'live.html',
     r"var say = r\.state === 'doubt'(.*?)\[r\.doubt\]", _REASONS),
    ('the phone scanner', 'scan.js',
     r"el\.verdictLabel\.textContent = !r\.ready(.*?)\}\[r\.doubt\]", _REASONS),
    # ...and the keypad, which can reach four of the six: it builds rate()'s
    # argument itself, with no legs and no card text. Naming the other two
    # there would be a branch no input can reach.
    # ...and lite's card with no browser, whose words are the page's in
    # Python (rpi/card_words.py, held to lite.html by rpi/test_card_words.py).
    ('lite\'s panel without a browser', 'rpi/card_words.py', r'DOUBT_LABEL = \{(.*?)\}', _REASONS),
    ('the keypad', 'ui.js',
     r"el\.verdictLabel\.textContent = r\.state === 'doubt'(.*?)\}\[r\.doubt\]",
     set(_OP_L.TYPED_DOUBT_REASONS)),
    ('the keypad\'s refusal', 'ui.js', r"toast\((.*?)\}\[r\.doubt\]",
     set(_OP_L.TYPED_DOUBT_REASONS)),
]
for _what, _file, _pat, _want in _TABLES:
    _src = open(os.path.join(ROOT, _file), encoding='utf-8').read()
    _m = re.search(_pat, _src, re.S)
    ok_('%s still has a table of doubt reasons (%s)' % (_what, _file), bool(_m))
    if not _m:
        continue
    # Comments stripped first. Every one of these tables carries a paragraph
    # saying why an entry is there, and a key read out of prose would let a
    # table pass on its own explanation.
    _body = re.sub(r'(?m)\s*(?://|#).*$', '', _m.group(1))
    _named = set(re.findall(r"(?:\A|[{,])\s*'?([a-z]+)'?\s*:", _body))
    _named &= _REASONS
    eq('%s names every reason it can be given' % _what,
       sorted(_want - _named), [])
    eq('...and none it cannot: %s' % _what, sorted(_named - _want), [])

# --- every word for a camera that cannot see is named where it is read ------
#
# The scanner's `blind` is a word, and the driving screen turns it into the
# label that stands where the verdict goes and the line saying what to do.
# A word the scan loop learns and the page does not reads CANNOT SEE with no
# line under it — honest, and no help to a driver who needs to know whether to
# reseat a cable or put the phone back. Read out of sight_now() itself, so a
# third word added there is a word this asks for.
_sp_src = open(os.path.join(ROOT, 'rpi/scan_pi.py'), encoding='utf-8').read()
_sight_body = _sp_src[_sp_src.index('\ndef sight_now('):]
_sight_body = _sight_body[:_sight_body.index('\ndef ', 1)]
_blind_words = set(re.findall(r"return '([a-z]+)'", _sight_body)) - {'seeing'}
ok_('sight_now() can say the camera cannot see (%r)' % sorted(_blind_words),
    len(_blind_words) >= 2)
_live_src = open(os.path.join(ROOT, 'live.html'), encoding='utf-8').read()
# ...and BLIND_CHIP, the same line as the chip the card shows with the
# sentence one tap away (showNotes): a word with a sentence and no chip would
# show nothing at all where the notice goes.
for _table in ('BLIND_LABEL', 'BLIND_NOTE', 'BLIND_CHIP'):
    _m = re.search(r'var %s = \{(.*?)\};' % _table, _live_src, re.S)
    _named = set(re.findall(r'(?:\A|[{,])\s*([a-z]+)\s*:', _m.group(1))) if _m else set()
    eq('live.html\'s %s names every word the scanner can send' % _table,
       sorted(_blind_words - _named), [])
    eq('...and none it cannot: %s' % _table, sorted(_named - _blind_words), [])

# --- every word the GPS gate refuses with is a line the maps can say --------
#
# rpi/gps.py's usable() is the one gate, and it answers with a word. The maps
# turn each word but `stale` (a grey dot, not a missing one) into the line in
# their corner, out of map-view.js's GPS_REFUSED. A word the gate learns and
# the table does not reads "GPS fix not judged", which is false of a fix that
# was judged. Read out of usable() itself, so a fifth word is asked for.
_gps_lint = open(os.path.join(ROOT, 'rpi/gps.py'), encoding='utf-8').read()
_usable_body = _gps_lint[_gps_lint.index('\ndef usable('):]
_usable_body = _usable_body[:_usable_body.index('\ndef ', 1)]
_gate_words = set(re.findall(r"return False, '([a-z]+)'", _usable_body))
ok_('gps.usable() refuses with words (%r)' % sorted(_gate_words),
    'stale' in _gate_words and len(_gate_words) >= 3)
_mv_src = open(os.path.join(ROOT, 'map-view.js'), encoding='utf-8').read()
_mv_m = re.search(r'var GPS_REFUSED = \{(.*?)\};', _mv_src, re.S)
_mv_named = (set(re.findall(r'(?:\A|[{,])\s*([a-z]+)\s*:', _mv_m.group(1)))
             if _mv_m else set())
eq("map-view.js's GPS_REFUSED has a line for every refusal but stale",
   sorted(_gate_words - {'stale'} - _mv_named), [])
eq('...and none for a word the gate cannot give', sorted(_mv_named - _gate_words), [])

# --- a rough fix as a disc's centre: what the word must promise -------------
#
# map-view.js's discFix centres a search disc on a card fix refused ONLY as
# `rough` (the owner's 17 Oct held card, 73 m, its end never searched). That
# is sound only because of the gate's order and figures, so they are held
# here: frozen asked before rough (a rough word promises a lat/lon not stuck),
# the freshness map-view.js checks (usable() says rough before it asks the
# age) is gps.py's own STALE_AFTER, and the cap sits above FIX_ERR_MAX, or no
# rough fix could ever pass it.
import gps as _gps_mod                                        # noqa: E402
ok_("gps.usable() asks frozen before rough",
    0 <= _usable_body.find("'frozen'") < _usable_body.find("'rough'"))
_mv_stale = re.search(r'var GPS_STALE_AFTER_S = ([\d.]+);', _mv_src)
eq("map-view.js's GPS_STALE_AFTER_S is gps.py's STALE_AFTER",
   float(_mv_stale.group(1)) if _mv_stale else None, _gps_mod.STALE_AFTER)
_mv_cap = re.search(r'var ROUGH_DISC_MAX_M = ([\d.]+);', _mv_src)
ok_("map-view.js's ROUGH_DISC_MAX_M is above gps.py's FIX_ERR_MAX",
    _mv_cap and float(_mv_cap.group(1)) > _gps_mod.FIX_ERR_MAX)

# --- a store's door in its bracket: one expression in two files ------------
#
# server.js searches an Uber card's "Store (<n> <street>)" for the restaurant
# guard by map-view.js searchPlan's bracket, and assemble.js heldPickup refuses
# a navigation screen's address as that store's by its own copy (bracketDoor:
# written when assemble.js loaded without map-view.js; it reads map-view.js's
# street types since 6 Nov, and this copy stays held here). Two copies of one rule drift, so
# the expression and its three-letter test are held to be the same.
# (map-view.js has named it BRACKET_DOOR too since bracketStore, an Uber
# store's name before it, came to share it with searchPlan: one bracketDoor
# there, read here by name.)
_as_src = open(os.path.join(ROOT, 'assemble.js'), encoding='utf-8').read()
_as_br = re.search(r'var BRACKET_DOOR = (/.*?/);', _as_src)
_mv_br = re.search(r'var BRACKET_DOOR = (/.*?/);', _mv_src)
_mv_three = re.search(r'function bracketDoor\(s\) \{\n\s*var br = BRACKET_DOOR\.exec\(s\);\n'
                      r'\s*return br && /\[A-Za-z\]\{3\}/\.test\(br\[1\]\)', _mv_src)
eq("assemble.js's BRACKET_DOOR is map-view.js searchPlan's bracket",
   _as_br.group(1) if _as_br else None, _mv_br.group(1) if _mv_br else 'missing')
ok_("...and both ask the same three letters of it",
    _mv_three is not None and "/[A-Za-z]{3}/.test(br[1])" in _as_src)

# --- a request the scan loop takes sits under its own comment --------------
#
# The loop takes four requests from the screens one after another, each under
# a paragraph saying what it is and why it is read at once. When the cost per
# mile was added it went in BETWEEN the drawn box's paragraph and the code it
# described, so "A box drawn on the live view ... fractions of the frame" sat
# directly over the cost-per-mile block and the box's own code had no comment
# at all. Nothing can check that a comment is true; this checks that each of
# these is on top of the code it names.
_scan_lines = open(os.path.join(ROOT, 'rpi/scan_pi.py'), encoding='utf-8').read().split('\n')


def _comment_over(code):
    """The comment block ending on the line right above `code`, as one string."""
    at = [i for i, line in enumerate(_scan_lines) if line.strip() == code]
    if len(at) != 1:
        return None
    above = []
    i = at[0] - 1
    while i >= 0 and _scan_lines[i].strip().startswith('#'):
        above.insert(0, _scan_lines[i].strip().lstrip('#').strip())
        i -= 1
    return ' '.join(above)


for _code, _says in (('taken = CX.take_request()', 'A box drawn on the live view'),
                     ('cost = settings_requested()', 'A cost per mile typed')):
    _over = _comment_over(_code)
    ok_('scan_pi.py: the comment right above `%s` is the one about it (%r)'
        % (_code, (_over or '')[:50]),
        _over is not None and _over.startswith(_says))

# --- the record of what has already been looked at -------------------------
#
# AUDITS.md exists so the same ground is not dug twice: what was fixed, what is
# known and still open, and — the half that actually saves the time — proposals
# that were checked against the code and found to be wrong.
#
# A stale one is worse than none. It would be read as current, and the whole
# point of it is to be believed without re-checking, so it is exactly the shape
# of this project's fifth fault: text making a claim the code does not honour.
# Neither check below can tell whether the PROSE is still true — nothing can —
# but both catch the way it actually rots, which is a file being renamed or
# added underneath it.
# Two files read as one ledger: the Done half moved to AUDITS-DONE.md when
# AUDITS.md reached the one-megabyte cap above (Nov 2026), and an entry
# claimed in both, or opening like one in the other, is the same rot as two
# in one file.
# AUDITS-DONE.md reached the same cap in turn (Dec 2026) and its later
# headings went to AUDITS-DONE-2.md: every AUDITS-DONE file is read, in name
# order, so a third split needs no change here.
_DONE_FILES = sorted(n for n in os.listdir(ROOT)
                     if re.match(r'AUDITS-DONE(-\d+)?\.md$', n))
_audits = '\n'.join(open(os.path.join(ROOT, n)).read()
                    for n in ['AUDITS.md'] + _DONE_FILES)
_readme = open(os.path.join(ROOT, 'README.md')).read()

ok_('the record of what has been audited is readable', len(_audits) > 500)
ok_('...and the README points at it', 'AUDITS.md' in _readme)

# What `"keepPlaces": false` does not reach, said where the setting is. The
# offer line and the heartbeat carry the car's position now, and a 📷 Snap
# keeps both (status.json) and the fix at the press (reader.json) whatever
# the setting says — test_loop holds reader_record to that. Both READMEs
# list what the setting misses; a snap left off that list is a driver told
# their positions are not kept, with a hundred folders of them on the Pi.
_kp_rpi = re.search(r'"settings": \{ "keepPlaces": false \}(.*?)\n### ',
                    _readme_rpi, re.S)
_kp_top = re.search(r"`\"keepPlaces\":\s+false` alongside(.*?)\n\n", _readme, re.S)
ok_("rpi/README.md's keepPlaces text says a 📷 Snap is outside it",
    bool(_kp_rpi) and '📷 Snap' in _kp_rpi.group(1)
    and 'whatever `keepPlaces` says' in _kp_rpi.group(1))
ok_("...and so does README.md's",
    bool(_kp_top) and '📷 Snap' in _kp_top.group(1))

# The keypad's withheld verdict, in the one page that tells a driver how to use
# the keypad. README said that answer came "on the rig only", while ui.js blanks
# the headline and every figure under it on four reasons and refuses LOG on
# the same four — so the screen the docs call the one to rely on could refuse
# its own entry with its documentation saying it cannot. Held to ui.js's own
# table, so a fifth label or a reworded one has to reach the README too.
_ui_src = open(os.path.join(ROOT, 'ui.js'), encoding='utf-8').read()
_ui_tbl = re.search(r"el\.verdictLabel\.textContent = r\.state === 'doubt'(.*?)\}\[r\.doubt\]",
                    _ui_src, re.S)
_ui_words = re.findall(r"[a-z]+: '([A-Z ]+)'", _ui_tbl.group(1)) if _ui_tbl else []
ok_('the keypad names a figure for each typed reason (%d)' % len(_ui_words),
    len(_ui_words) == len(_OP_L.TYPED_DOUBT_REASONS))
_unsaid = [_w for _w in _ui_words if _w not in re.sub(r'\s+', ' ', _readme)]
ok_('README says what the keypad shows when it withholds a rate%s'
    % (' (not ' + ', '.join(_unsaid) + ')' if _unsaid else ''), not _unsaid)
ok_('...and no longer says that answer is the rig\'s alone',
    'on the rig only' not in _readme)
# ...and the two the camera screens add, held to live.html's own table the same
# way. The README called both of them a card "whose second leg the camera could
# not time" that "name the figure to check", which is true of `leg` alone:
# `screen` reads NOT AN OFFER, and there is no figure on a route planner to
# check against anything.
_live_tbl = re.search(r"setText\(el\.verdictLabel,\s*\{(.*?)\}\[r\.doubt\]",
                      open(os.path.join(ROOT, 'live.html'), encoding='utf-8').read(), re.S)
_cam = dict(re.findall(r"([a-z]+): '([A-Z ]+)'", _live_tbl.group(1))) if _live_tbl else {}
_cam = {_k: _v for _k, _v in _cam.items() if _k not in _OP_L.TYPED_DOUBT_REASONS}
_cam_unsaid = [_v for _v in _cam.values() if _v not in re.sub(r'\s+', ' ', _readme)]
ok_('README names what the camera screens add (%d)%s'
    % (len(_cam), ' (not ' + ', '.join(_cam_unsaid) + ')' if _cam_unsaid else ''),
    len(_cam) == len(_OP_L.DOUBT_REASONS) - len(_OP_L.TYPED_DOUBT_REASONS)
    and not _cam_unsaid)
ok_('...and does not call a screen that is not an offer a figure to check',
    'name the figure to check' not in _readme)

# ...and the phone scanner's limits list, which said "Only Uber's current card
# wording is handled" while the shared parser reads a DoorDash card that states
# a deadline instead of a duration, and rates it — `$8.75 / Deliver by 7:15 PM
# / 5.2 mi` read at 6:45 PM is 30 minutes, $14.38/hr, PASS. A driver told the
# phone cannot read that card does not point it at one. Held while the parser
# holds the grammar: the day it is dropped, the doc sentence goes with it.
_scanning = open(os.path.join(ROOT, 'SCANNING.md'), encoding='utf-8').read()
_limits = _scanning[_scanning.index('## Known limits'):]
_limits = _limits[:_limits.index('\n## ', 1)]
if 'deliverBy' in _js_src:
    ok_('SCANNING.md\'s limits name the deadline card the parser reads',
        'Deliver by' in _limits)
    # ...and the two sentences that reasoned about a deadline card as if it were
    # safe from the clock, or unanswerable from the card. doctor.py said "the
    # money is protected and the clock is not": measured on the real parser, a
    # $10.86 / 7.4 mi / Deliver by 9:15 PM card read at 8:30 PM is $11.52/hr
    # PASS, and a confident $34.56/hr GO with no doubt reason when the clock is
    # 30 minutes fast. advice.js gave "not one card in 836 stated a deadline"
    # as why "in time" has nothing to be measured against — backwards for the
    # one card shape where it is printed. Held as text, not as a test of the
    # wrong GO: a case asserting that GO would be a record of what the rig
    # does passed off as what it should do.
    _doctor = open(os.path.join(ROOT, 'rpi', 'doctor.py'), encoding='utf-8').read()
    ok_('doctor.py no longer says a wrong clock leaves the money protected',
        'So the money is protected' not in _doctor)
    ok_('advice.js no longer says a deadline card has nothing to measure against',
        'has nothing on the card to be measured against' not in re.sub(
            r'[\s*]+', ' ', open(os.path.join(ROOT, 'advice.js'),
                                   encoding='utf-8').read()))
    for _doc, _txt in (('SCANNING.md', _scanning), ('rpi/README.md', _readme_rpi)):
        ok_('%s no longer says only Uber\'s wording is handled' % _doc,
            'Only Uber\'s current card wording' not in _txt)
# ...and Uber's, the day the parser reads it. The limits said a deadline was
# "the DoorDash shape" and that none of the driver's offers stated one, while
# an Uber Eats card stating `Est. delivery 4:15 PM` had reached the rig and gone
# unread. Keyed on the wording being in the rule, so the sentence and the
# grammar go together.
if r'est\\s*[.,]?\\s*delivery' in _js_src:
    ok_('SCANNING.md\'s limits name Uber\'s Est. delivery card as well',
        'Est. delivery' in _limits)

# Every path it names in backticks is a path that exists. A doc naming a file
# that was renamed a year ago is a doc nobody trusts the rest of.
for _named in sorted(set(re.findall(r'`([A-Za-z0-9_./-]+\.(?:js|py|html|css|md|sh))`',
                                    _audits))):
    ok_('AUDITS.md names a file that exists: %s' % _named,
        os.path.exists(os.path.join(ROOT, _named)))

# ...and the arithmetic it prints is the arithmetic that runs. The README's
# "The math" block is the only place in the project that states the four rates
# as formulas, and it said `$/mile = pay / miles` while offer-parser.js had
# divided `net` since running costs were added — so the one document a driver
# would check the rig against had never matched it, on the figure this project
# has a Settled entry about. Found by reading the block, not by any check;
# this is the check.
#
# Right-hand sides only, and matched as text against the expression in the
# parser rather than evaluated: a checker that worked the rates out itself
# would be a second implementation to keep in step, which is the fault it is
# here to prevent.
_parser_js = open(os.path.join(ROOT, 'offer-parser.js'), encoding='utf-8').read()
_math = re.search(r'## The math\n+```\n(.*?)```', _readme, re.S)
ok_('the README states the arithmetic', bool(_math))
if _math:
    for _rate, _expr in (('$/hour', 'net / (minutes / 60)'),
                         ('$/min', 'net / minutes'),
                         ('$/mile', 'net / miles')):
        _line = re.search(r'^\s*%s\s*=\s*(.+?)\s*$' % re.escape(_rate),
                          _math.group(1), re.M)
        ok_('the README gives a formula for %s' % _rate, bool(_line))
        if _line:
            ok_('...and it is the one offer-parser.js runs: %s = %s'
                % (_rate, _line.group(1)),
                _line.group(1) == _expr and _expr in _parser_js)

# ...and the Targets section does not say the settings never leave the phone.
# It did — "stored on the phone only" — in the same section whose table says
# cost per mile, served by the rig, is sent to the rig; two answers in one
# section, and the first one false once ui.js posts to /api/settings. Tied to
# that post, so the claim may come back only if the posting goes.
_targets = re.search(r'## Targets.*?(?=\n## )', _readme, re.S)
_ui_js = open(os.path.join(ROOT, 'ui.js'), encoding='utf-8').read()
ok_('the README has a Targets section', bool(_targets))
if _targets and "'/api/settings'" in _ui_js:
    _phone_only = re.findall(r'[Ss]ettings[^.]*?\bon the phone only',
                             re.sub(r'\s+', ' ', _targets.group(0)))
    ok_('...which does not say the settings stay on the phone while the '
        'keypad sends cost per mile to the rig (%r)' % _phone_only[:1],
        not _phone_only)

# ...and the README's own table covers every file the repo ships at the top
# level, so the next one added has to be written down rather than quietly left
# out. AUDITS.md itself was missing from it until this check was written.
# README.md is not asked to list itself. Everything else is, in whichever form
# the table already uses — some are named in backticks and some are linked.
_shipped = sorted(f for f in os.listdir(ROOT)
                  if os.path.isfile(os.path.join(ROOT, f))
                  and f.rsplit('.', 1)[-1] in ('js', 'html', 'css', 'md', 'webmanifest')
                  and f not in ('package.json', 'package-lock.json', 'README.md'))
for _f in _shipped:
    ok_('the README names %s' % _f,
        ('`%s`' % _f) in _readme or ('(%s)' % _f) in _readme)

# ...and nothing in it is said twice. Both shapes below are real, and both came
# out of the scripts that move an entry from Open into Done once it is fixed:
# the lift left the original behind — four copies of one entry before anything
# noticed — and once stranded an entry's closing sentence in Open as a heading
# with no body under it. Neither check can tell whether the prose is true, and
# nothing can, but this rot has a shape and the shape is checkable. Both failed
# the file as committed, which is the only reason to believe either.

# A bold run of four words or more is a claim, not emphasis. `**not**`,
# `**never**` and `**Done**` repeat freely and are meant to; a sentence is not
# emphasis and has no business appearing twice.
_claims = {}
for _bold in re.findall(r'\*\*(.+?)\*\*', _audits, re.S):
    _bold = re.sub(r'\s+', ' ', _bold).strip()
    if len(_bold.split()) >= 4:
        _claims[_bold] = _claims.get(_bold, 0) + 1
_twice = sorted(_c[:60] for _c, _n in _claims.items() if _n > 1)
ok_('AUDITS.md makes each claim once, not %s' % (_twice[:2] or 'twice'),
    not _twice)

# ...and no two entries open alike. This is the half the rule above cannot see:
# an entry that was moved and then EDITED is not a duplicate string. Open said
# "The two ends of a job ARE taken off the two ends of a list..." while Done
# said "...WERE taken off...", so the ledger called one bug fixed and
# outstanding at the same time, which is worse than either alone. 64 headings
# today and no other pair comes within 20 characters, so the threshold is not
# cut to fit the one case that prompted it.
_heads = []
for _sec in re.split(r'^## ', _audits, flags=re.M)[1:]:
    for _para in re.split(r'\n\s*\n', _sec):
        _lead = re.match(r'\*\*(.+?)\*\*', _para.strip(), re.S)
        if _lead:
            _heads.append(re.sub(r'\s+', ' ', _lead.group(1)).strip())
_alike = sorted(set(_a[:60] for _i, _a in enumerate(_heads)
                    for _b in _heads[_i + 1:]
                    if _a[:20].lower() == _b[:20].lower()))
ok_('AUDITS.md keeps each entry in one section, not %s' % (_alike[:2] or 'two'),
    not _alike)

# --- the reasons a Trip Planner gives the order in the car no end -------------
#
# assemble.js's plannerDestination decides (it was rpi/scan_pi.py's
# planner_destination until Stage 3), and server.js puts its word on the
# planner line; live.html's UNFILED_SAID has the panel's words for each.
# Two lists in two files that have to be the same list: a reason the
# assembler gives that the page has no entry for is a TypeError on the driving
# screen, and an entry it never gives is a branch no input reaches.
# Read out of both files, as the doubt reasons above are.
_asm_src = open(os.path.join(ROOT, 'assemble.js'), encoding='utf-8').read()
_pd = _asm_src[_asm_src.index('\n  function plannerDestination('):]
_pd = _pd[:_pd.index('\n  function ', 1)]
_given = set(re.findall(r"why: '([a-z]+)'", _pd))
_live_src = open(os.path.join(ROOT, 'live.html'), encoding='utf-8').read()
_said = re.search(r'var UNFILED_SAID = \{(.*?)\n  \};', _live_src, re.S)
eq('live.html has words for every reason planner_destination gives, and no other',
   sorted(re.findall(r'^    ([a-z]+): function', _said.group(1), re.M)) if _said else None,
   sorted(_given))
ok_('...and planner_destination gives some (%r)' % sorted(_given), len(_given) >= 3)

# --- no text says the crop finds the card by its content ----------------------
#
# The crop stopped fitting itself to the card long ago (rpi/README.md, "The
# crop stopped chasing the card"): it is placed from the card's measured share
# of the quad, or it is the box the driver drew. Two texts went on saying
# otherwise — scan_pi's setup line told the driver "the crop is fitted to the
# card by content" on every close mount, and autopilot said "the crop finds
# the card by content now" — and cropbox.py's "read exactly this" became half
# true the day a read through the card box could be read again through a card
# found above it (cardfind.py). Each now says what the code does; this keeps
# the old sentences from coming back.
_STALE_CROP = re.compile(r'by content|crop (?:is )?(?:found|fitted|finds|fits)\b', re.I)
for _name in ('scan_pi.py', 'autopilot.py', 'cropbox.py'):
    _src = open(os.path.join(ROOT, 'rpi', _name), encoding='utf-8').read()
    eq('rpi/%s does not say the crop is found or fitted by content' % _name,
       [m.group(0) for m in _STALE_CROP.finditer(_src)], [])
ok_('...and rpi/cropbox.py, which says a drawn box is read exactly, names the one '
    'read that is not',
    'cardfind' in open(os.path.join(ROOT, 'rpi', 'cropbox.py'), encoding='utf-8').read())

# --- drawing how each place was found asks nothing ----------------------------
#
# The driver asked to see how the rig located each place. What is drawn is
# what the walk already decided, off the answers it already holds (the
# NucBox's list kept as `seen`, the public walk's `asked`): drawing must never
# be the thing that asks. The browser suites count what reached the network
# on the fixtures they drive; this holds the drawing code itself to calling
# nothing that asks — a fetch, the geocoder, the NucBox — on any path.
def _js_function(src, name):
    """The body of `function name(` in src, by brace depth, or None."""
    at = src.find('function %s(' % name)
    if at < 0:
        return None
    i = src.index('{', at)
    depth = 0
    for j in range(i, len(src)):
        if src[j] == '{':
            depth += 1
        elif src[j] == '}':
            depth -= 1
            if depth == 0:
                return src[i:j + 1]
    return None


_ASKS = re.compile(r'\bfetch\(|\.place\(|\.lookup\(|\.walk\(|\.search\(|\.corner\('
                   r'|\.stretch\(|\.road\(|\.detour\(|\.get\(|XMLHttpRequest|nbxSettings')
_mv_src = open(os.path.join(ROOT, 'map-view.js'), encoding='utf-8').read()
for _file, _src, _fn in (('live.html', _live_src, 'drawHow'),
                         ('map-view.js', _mv_src, 'located'),
                         ('map-view.js', _mv_src, 'discShape'),
                         ('map-view.js', _mv_src, 'howFound')):
    _body = _js_function(_src, _fn)
    eq('%s\'s %s draws what was decided and asks nothing (%r)'
       % (_file, _fn, _body and _ASKS.findall(_body)),
       _body is not None and _ASKS.findall(_body), [])

# --- the screens a sighting can be typed as -----------------------------------
#
# offer_parser.screen_type and offer-parser.js's screenType each name the
# screens in a SCREENS list, and server.js tallies a sighting under whatever
# name arrives. Two lists in two languages that must be one list: a name one
# port returns and the other never does is a count that moves on one side
# only. Read out of both files, and held to what each classifier can return
# — a name on the list that no branch returns is a branch no input reaches —
# and to the shared corpus, which has a case for every one.
_op_src = open(os.path.join(ROOT, 'rpi', 'offer_parser.py'), encoding='utf-8').read()
_opjs_src = open(os.path.join(ROOT, 'offer-parser.js'), encoding='utf-8').read()
_py_list = re.search(r'^SCREENS = \((.*?)\)', _op_src, re.S | re.M)
_js_list = re.search(r'var SCREENS = \[(.*?)\];', _opjs_src, re.S)
_py_screens = re.findall(r"'([A-Za-z.]+)'", _py_list.group(1)) if _py_list else None
_js_screens = re.findall(r"'([A-Za-z.]+)'", _js_list.group(1)) if _js_list else None
eq('the two ports\' screen lists are held equal', _py_screens, _js_screens)
_py_body = _op_src[_op_src.index('\ndef _screen('):]
_py_body = _py_body[:_py_body.index('\ndef ', 1)]
_js_body = _js_function(_opjs_src, 'screenOf') or ''
eq('...and every screen the Python classifier returns is on its list, and every '
   'one on it is returned', sorted(set(re.findall(r"return '([A-Za-z.]+)'", _py_body))),
   sorted(_py_screens or []))
eq('...and the same of the JavaScript one',
   sorted(set(re.findall(r"return '([A-Za-z.]+)'", _js_body))), sorted(_js_screens or []))
eq('...and the shared corpus has a case for every one',
   sorted(set(_c['expect']['screen'] for _c in _cases.get('screens', []))),
   sorted(_py_screens or []))

# The order in the car is a LIST since Stage 4 (MAX_HELD in server.js), read
# through heldOrders() and holding(). The one-slot name it had, `scanner.holding`,
# must be read nowhere: a reader of the old shape would answer "is an order in
# the car" off a field nothing writes, and say no for the rest of the shift.
# Asked of every JavaScript file the server and the panel run, comments
# included, so the name cannot come back in a comment that then misleads.
_slot_readers = []
for _jsf in sorted(glob.glob(os.path.join(ROOT, '*.js')) + glob.glob(os.path.join(ROOT, '*.html'))):
    _src = open(_jsf, encoding='utf-8').read()
    for _n, _line in enumerate(_src.split('\n'), 1):
        if 'scanner.holding' in _line:
            _slot_readers.append('%s:%d' % (os.path.basename(_jsf), _n))
eq('nothing reads the old single scanner.holding shape directly', _slot_readers, [])

# The loop's note on the phone view said it composed "eight times a second
# instead of twenty-five" while SNAPSHOT_SCREEN was fifteen and SNAPSHOT_FAST
# thirty. Held to the two constants, in words, as the note gives them.
_WORDS = {8: 'eight', 10: 'ten', 15: 'fifteen', 20: 'twenty', 25: 'twenty-five', 30: 'thirty'}
_rates = re.search(r"composing (\S+) times a\s+#?\s*second instead of the scene view's (\S+?)\W",
                   _sp_src)
_consts = re.search(r'^SNAPSHOT_SCREEN = 1 / ([0-9.]+)$', _sp_src, re.M), \
    re.search(r'^SNAPSHOT_FAST = 1 / ([0-9.]+)$', _sp_src, re.M)
eq("the loop's note gives the phone view's rate and the scene view's as the constants do",
   _rates and _rates.groups(),
   tuple(_WORDS.get(round(float(c.group(1)))) for c in _consts) if all(_consts) else None)

# The planner's stitch window (STITCH_MS in assemble.js) against the spacing of
# the scanner's unpressed reads with the heat guard on (SCREEN_AUTO_HOT in
# rpi/scan_pi.py): two pages of one list read a scroll apart must fall inside
# it, with one read missed between them. It was 20 s against 30 s, so a hot Pi
# never stitched a planner at all. Two constants in two languages, held
# together here because nothing else would notice one move.
_stitch = re.search(r'var STITCH_MS = (\d+);',
                    open(os.path.join(ROOT, 'assemble.js'), encoding='utf-8').read())
_hot = re.search(r'^SCREEN_AUTO_HOT = ([\d.]+)',
                 open(os.path.join(ROOT, 'rpi', 'scan_pi.py'), encoding='utf-8').read(), re.M)
ok_('assemble.js STITCH_MS (%s ms) is at least twice rpi/scan_pi.py SCREEN_AUTO_HOT (%s s)'
    % (_stitch and _stitch.group(1), _hot and _hot.group(1)),
    _stitch and _hot and int(_stitch.group(1)) >= 2 * float(_hot.group(1)) * 1000)

# --- server.js keeps one copy of each rule (the server review, Nov 2026) ------
#
# The review found a function nothing called (storeWaitOfHold) and the same
# arithmetic written out by hand where the file already had it: three medians
# beside percentileOf, which journal.html's own medians are held to. A rule in
# two places is two answers the first time one is touched. Code only: the
# comments are stripped first, so a function named in prose is still uncalled.
_srv = open(os.path.join(ROOT, 'server.js'), encoding='utf-8').read()
_srv_code = re.sub(r'//[^\n]*', '', re.sub(r'/\*[\s\S]*?\*/', '', _srv))
_srv_lone = [_n for _n in re.findall(r'^function (\w+)\(', _srv, re.M)
             if len(re.findall(r'\b%s\b' % _n, _srv_code)) == 1]
eq('every top-level function in server.js has a caller in its code', _srv_lone, [])
eq('server.js works a median out by percentileOf, not by hand (`.length % 2 ?`)',
   re.findall(r'\.length % 2 \?[^\n]*', _srv_code), [])
# ...and rpi/config.json's switches (carryTwo, screenDrop) through settingOn
# alone: they were one reader written twice, each statting the file per call
# with a cache of its own.
eq('server.js reads each rpi/config.json switch through settingOn, not its own copy of the reader',
   (re.findall(r'cfg\.settings\.\w+ === true', _srv_code), len(re.findall(r'^function settingOn\(', _srv, re.M))),
   ([], 1))
# ...and 1 Jan 2100 is CLOCK_BELIEVABLE_UNTIL, written out once: six clamps
# had gone on spelling the number beside the name.
eq('server.js writes 4102444800000 once, as CLOCK_BELIEVABLE_UNTIL',
   re.findall(r'[^\n]*\b4102444800000\b[^\n]*', _srv_code),
   ['var CLOCK_BELIEVABLE_UNTIL = 4102444800000;'])
# ...and every JSON answer through sendJson: fifty-four handlers spelled out
# the stringify and the Content-Type literal, and one that dropped the charset
# would have answered unlike its neighbours with nothing to say so (the
# server's second round, Nov 2026). send() is handed that type in sendJson.
_json_sends = [_m for _m in re.findall(r'\bsend\(res,[^;]*;', _srv_code) if 'application/json' in _m]
eq('server.js hands send() the JSON Content-Type in one place, sendJson',
   (len(_json_sends), bool(_json_sends) and 'JSON.stringify(obj)' in _json_sends[0]), (1, True))
# ...and the path as asked worked out once, in route(): it was read off the
# URL 26 times, once a door, and again by four of the routes it hands off to.
# Through lite/lite.js's askedPath since lite and route() worked it out
# differently (Nov 2026), so the spelling is counted there too.
_lite_code = open(os.path.join(ROOT, 'lite', 'lite.js'), encoding='utf-8').read()
eq("server.js works out the path as asked once (Lite.askedPath, lite/lite.js's req.url up to its '?')",
   (len(re.findall(r"req\.url\.split\('\?'\)\[0\]", _srv_code)),
    len(re.findall(r"Lite\.askedPath\(req\.url\)", _srv_code)),
    len(re.findall(r"\.split\('\?'\)\[0\]", _lite_code))), (0, 1, 1))
# ...and route()'s order, which the split out of markRoute and journalRoute had
# to keep: every door that takes a POST is asked before the gate that refuses
# all but GET and HEAD, the journal's sync doors with them, and the journal's
# pages after the path is decoded, so the two calls of journalRoute sit on
# either side of both.
_route = _srv_code[_srv_code.index('function route(req, res) {'):]
_route = _route[:_route.index('\n}\n')]
_gate = _route.find("if (req.method !== 'GET' && req.method !== 'HEAD')")
_decode = _route.find('pathname = Lite.decodedPath(req.url)')
eq('route() asks every POST door, and the journal\'s sync doors, before its GET-only gate, '
   'and the journal\'s pages after the decode',
   (_gate > 0 and all(_m.start() < _gate for _m in re.finditer(r"req\.method === 'POST'", _route)),
    0 < _route.find('return journalRoute(req, res, p);') < _gate < _decode
    < _route.find('return journalRoute(req, res, pathname);')),
   (True, True))

# --- what a new session reads first: CLAUDE.md --------------------------------
#
# The lite edition was decided once, with reasons, and a session that does not
# know it will propose the obvious thing — a separate repository — or give lite
# its own copy of a parser. CLAUDE.md is loaded at the start of every session,
# so the decision is recorded there and held here: the file exists, says where
# lite lives and that the money code never forks, carries the settled list,
# and points at AUDITS.md, whose Settled section has the entry with the
# reasons. Prose cannot be checked for truth, but these are the sentences
# whose absence would cost a day.
_claude_md_path = os.path.join(ROOT, 'CLAUDE.md')
ok_('CLAUDE.md exists at the root, where each session finds it', os.path.exists(_claude_md_path))
_claude_md = open(_claude_md_path, encoding='utf-8').read() if os.path.exists(_claude_md_path) else ''
_cm = re.sub(r'\s+', ' ', _claude_md)
ok_('...and is short enough to be read every time (%d lines)' % _claude_md.count('\n'),
    0 < _claude_md.count('\n') <= 120)
for _says, _why in (
        ('## The lite edition', 'has a Lite edition section'),
        ('mode of this repository', 'says lite is a mode, not a separate repository'),
        ('`lite/`', 'says where lite lives'),
        ('`LITE=1`', 'names the flag'),
        ('`lite` branch', 'names the lite branch'),
        ('must never fork', 'says the money code is shared and never forks'),
        ('behind the full mode', 'says features go in behind the full mode'),
        ('`rpi/offer_parser.py`', 'names the twin parsers'),
        ('`tests/fixtures/cases.json`', '...and their corpus'),
        ('`git commit -S`', 'says commits are signed'),
        ('No model names', 'says no model names'),
        ('Tailscale IPs', 'says what must never be committed'),
        ('release gate', 'says main moves only through the gate'),
        ('AUDITS.md', 'points at AUDITS.md'),
        ('rpi/README.md', 'points at rpi/README.md')):
    ok_('CLAUDE.md %s' % _why, _says in _cm)
for _rule in ('$/mile', 'payout floors', 'pace', 'heat map', 'Silence is never read as an accept',
              'seventh control', 'never presses the phone', 'never a pin, a GPS drop or a figure'):
    ok_('CLAUDE.md carries the settled rule: %s' % _rule, _rule in _cm)
# ...and the reasons are in the ledger, under Settled, where the rest are.
_settled = _audits[_audits.index('## Settled'):_audits.index('\n## ', _audits.index('## Settled') + 3)]
ok_("AUDITS.md's Settled has the lite decision", 'Lite is a mode of this repository' in _settled)
# Every path the file names in backticks exists, as AUDITS.md's must.
for _named in sorted(set(re.findall(r'`([A-Za-z0-9_./-]+\.(?:js|py|html|css|md|sh|json))`',
                                    _claude_md))):
    # ...but the calibration, which the rig writes at its first start and git
    # ignores: named because it is where the config key lives.
    if _named == 'rpi/config.json':
        continue
    ok_('CLAUDE.md names a file that exists: %s' % _named,
        os.path.exists(os.path.join(ROOT, _named)))

# leaflet.css arrives after each page's own sheet (MV.needLeaflet adds it when
# the map is first wanted), so a bare `.leaflet-container` rule in the page
# loses to Leaflet's own grey on order and colours nothing. map.html's was
# given its id (3e7db76); journal.html kept one, dead, after that.
_bare_lc = [_p for _p in ('journal.html', 'map.html', 'live.html')
            if re.search(r'(?m)^\s*\.leaflet-container\s*\{',
                         open(os.path.join(ROOT, _p), encoding='utf-8').read())]
eq('no page that loads Leaflet after its own sheet styles a bare .leaflet-container',
   _bare_lc, [])
# ...nor a descendant one under the map's own id: L.map(el) makes `el` the
# container, so `#liveMap .leaflet-container` matched nothing and the live
# map flashed Leaflet's default while its tiles loaded.
_desc_lc = [_p for _p in ('journal.html', 'map.html', 'live.html')
            if re.search(r'#\w+\s+\.leaflet-container\s*\{',
                         open(os.path.join(ROOT, _p), encoding='utf-8').read())]
eq('no page styles .leaflet-container as a descendant of a map id that is itself the container',
   _desc_lc, [])

# No model names anywhere in the repository's text: a convention CLAUDE.md
# states, held across every file the repo ships.
_MODEL = re.compile(r'\b(Opus|Sonnet|Haiku)\b|claude-(?:opus|sonnet|haiku|instant|[0-9])', re.I)
_named_models = []
for _dir, _subdirs, _names in os.walk(ROOT):
    _subdirs[:] = [d for d in _subdirs if d not in ('.git', 'node_modules', 'vendor', '.claude')]
    for _name in _names:
        if not _name.endswith(('.py', '.js', '.html', '.md', '.sh', '.css', '.json')):
            continue
        _f = os.path.join(_dir, _name)
        if os.path.relpath(_f, ROOT) == os.path.join('rpi', 'test_lint.py'):
            continue    # this file, whose pattern names what it looks for
        with open(_f, encoding='utf-8', errors='replace') as _fh:
            if _MODEL.search(_fh.read()):
                _named_models.append(os.path.relpath(_f, ROOT))
eq('no file names a model', _named_models, [])

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d static checks passed' % ok)
sys.exit(1 if bad else 0)
