"""The preflight, which is the one thing a driver runs when nothing works.

    python3 rpi/test_doctor.py

A diagnostic that crashes is worse than no diagnostic: it is a second fault on
top of the one being chased, on a headless machine, by somebody who is already
stuck. So the first thing checked here is simply that it runs to the end and
says something about everything, whatever this machine happens to be missing —
and this machine is missing plenty, which is the point. It has no camera.

The second thing is the distinction the report exists to draw. Some of what it
finds stops the rig dead and some of it only makes the rig worse, and mixing
those two is how a preflight becomes noise. A missing camera is blocking. A
reading engine that spawns a process per card is half the speed and reads every
card correctly, so it is worth a line and must not be a refusal to start.

That second kind is the hard one to test, because it is invisible from outside:
the fallback is deliberate and silent. UBERSCAN_TESSERACT=binary forces it, so
the same machine can be asked both ways and the two answers compared.
"""

import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))

ok = bad = 0


def eq(name, got, want):
    global ok, bad
    if got == want:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def no_(name, cond):
    eq(name, bool(cond), False)


def ok_(name, cond):
    eq(name, bool(cond), True)


def run(**env):
    """The real doctor, as a driver runs it."""
    out = subprocess.run([sys.executable, os.path.join(HERE, 'doctor.py')],
                         capture_output=True, text=True, timeout=300,
                         env=dict(os.environ, **env))
    return out


LINE = re.compile(r'^(ok  |FAIL) {2}(\S.*?) {2,}(.*)$')


def findings(text):
    """{name: passed} for every line the report actually printed."""
    found = {}
    for line in text.splitlines():
        m = LINE.match(line)
        if m:
            found[m.group(2).strip()] = m.group(1) == 'ok  '
    return found


def blocking_count(text):
    m = re.search(r'(\d+) blocking problem', text)
    return int(m.group(1)) if m else 0


# --- it runs to the end, on a machine with most of it missing ---------------
report = run()
ok_('the preflight runs at all', report.returncode in (0, 1))
ok_('...without a traceback', 'Traceback' not in report.stderr)
ok_('...and says what it is', 'preflight' in report.stdout)
seen = findings(report.stdout)
ok_('...checking a good few things', len(seen) >= 8)

# Every line has to be one or the other. A check that prints neither is a check
# nobody can act on, and this report is read by somebody already stuck.
for line in report.stdout.splitlines():
    body = line.strip()
    if not body or body.startswith(('fix:', 'Uber Scan', 'All good', 'Nothing',
                                    'python3', ' ')) or 'blocking' in body:
        continue
    ok_('every finding is marked ok or FAIL: %r' % body[:44], LINE.match(line))

# The things the rig cannot run without, and the things it merely needs told
# about, both have to be in there.
for name in ('numpy', 'cv2', 'pytesseract', 'tesseract binary',
             'reading engine', 'scratch space'):
    ok_('the report covers %s' % name, name in seen)

# --- the report's own claims are true of this machine ----------------------
#
# A preflight that says "ok" without looking is the failure mode here, so the
# two added checks are compared against the thing they claim to describe.
sys.path.insert(0, HERE)
import handoff as HO                                          # noqa: E402
import pipeline as PL                                         # noqa: E402

eq('the engine it reports is the engine that would be used',
   seen.get('reading engine'), bool(PL._tess_lib()))
eq('the scratch space it reports is where files would go',
   seen.get('scratch space'), HO._dir() != HO.HERE)

# --- the camera's modes are the camera's, and the backup's age is real -------
#
# The modes line printed the IMX519's two sizes over a literal True whatever
# the camera was. A fake picamera2 on the path answers with whatever modes the
# check wants, and the doctor has to print those.
import json                                                   # noqa: E402
import tempfile                                               # noqa: E402
import time                                                   # noqa: E402

fakes = tempfile.mkdtemp()


def fake_camera(sizes):
    with open(os.path.join(fakes, 'picamera2.py'), 'w') as fh:
        fh.write('class Picamera2(object):\n'
                 '    @staticmethod\n'
                 '    def global_camera_info():\n'
                 '        return [{"Model": "fakecam"}]\n'
                 '    sensor_modes = %r\n'
                 '    def close(self):\n'
                 '        pass\n' % [{'size': tuple(sz)} for sz in sizes])
    return dict(PYTHONPATH=fakes + os.pathsep + os.environ.get('PYTHONPATH', ''))


small = run(**fake_camera([(1920, 1080)]))
eq('a sensor with only a small mode fails the modes check',
   findings(small.stdout).get('full-frame modes available'), False)
ok_('...printing the size the sensor reported', '1920x1080' in small.stdout)
ok_('...and not the size the doctor used to assume', '2328x1748' not in
    [l for l in small.stdout.splitlines() if 'full-frame' in l][0])
big = run(**fake_camera([(2328, 1748), (4656, 3496)]))
eq('a sensor with the full frame passes it',
   findings(big.stdout).get('full-frame modes available'), True)
ok_('...printing both modes', '4656x3496' in big.stdout)

# --- can this rig focus, asked of the loader rather than of the listing -----
#
# `tuning_report` searches every ISP's directory on purpose, so that an
# autofocus tuning sitting in the wrong one can be SHOWN — that is the
# diagnosis somebody needs. This turned the listing into the verdict, so a Pi 4
# with an AF tuning under rpi/pisp and none under rpi/vc4 — the state camera.py
# records this machine having been in — printed "ok  autofocus available" and
# ended "All good." over a lens libcamera will never move, while the rig's own
# answer for the same machine is `supported: False`, spoken by the autopilot as
# "no working autofocus". The fix line, the one instruction that repairs it,
# was suppressed exactly when it was needed.
def ipa_tree(vc4_af, pisp_af):
    """A libcamera tuning tree, with autofocus where asked for."""
    root = tempfile.mkdtemp()
    for pipeline, af in (('pisp', pisp_af), ('vc4', vc4_af)):
        if af is None:
            continue
        where = os.path.join(root, 'rpi', pipeline)
        os.makedirs(where)
        body = {'algorithms': ([{'rpi.af': {}}] if af else []) + [{'rpi.lux': {}}]}
        with open(os.path.join(where, 'imx519.json'), 'w') as fh:
            json.dump(body, fh)
    return root


_stranded = run(UBERSCAN_IPA_ROOT=ipa_tree(vc4_af=False, pisp_af=True))
eq('an autofocus tuning this pipeline cannot load is not a working autofocus',
   findings(_stranded.stdout).get('autofocus available'), False)
ok_('...saying it is the wrong pipeline rather than that it is missing (%r)'
    % [l for l in _stranded.stdout.splitlines() if 'autofocus' in l][:1],
    any('not in the pipeline this machine runs' in l
        for l in _stranded.stdout.splitlines()))
ok_('...and still showing the file, which is the diagnosis',
    any('pisp' in l and 'AF' in l for l in _stranded.stdout.splitlines()))
ok_('...marked as the one nothing here will load',
    any('not loaded here' in l for l in _stranded.stdout.splitlines()))
ok_('...and giving back the instruction that repairs it',
    'UBERSCAN_TUNING=' in _stranded.stdout)
no_('...so the report does not end by calling that rig fine',
    'All good.' in _stranded.stdout)
# The two controls. A tuning this pipeline CAN load and that focuses passes,
# and one it can load that cannot focus fails for the other reason.
_loadable = run(UBERSCAN_IPA_ROOT=ipa_tree(vc4_af=True, pisp_af=False))
eq('a tuning this pipeline loads and that focuses passes',
   findings(_loadable.stdout).get('autofocus available'), True)
_nofocus = run(UBERSCAN_IPA_ROOT=ipa_tree(vc4_af=False, pisp_af=None))
eq('a tuning this pipeline loads that cannot focus fails',
   findings(_nofocus.stdout).get('autofocus available'), False)
ok_('...for the reason it actually has',
    any('contain an AF algorithm' in l for l in _nofocus.stdout.splitlines()))

# The backup. A stamp sync.py wrote a day and a half ago is a copy machine
# that has not answered for a day and a half, and the report says so.
journal_dir = tempfile.mkdtemp()
journal = os.path.join(journal_dir, 'journal.jsonl')
open(journal, 'w').close()
with open(journal + '.synced', 'w') as fh:
    json.dump({'at': int(time.time() * 1000) - 36 * 3600000, 'to': 'http://nuc:8080',
               'have': 12}, fh)
stale = run(JOURNAL=journal)
eq('a backup a day and a half old fails the backup check',
   findings(stale.stdout).get('offers backed up off the car'), False)
ok_('...saying how old it is (%r)' % [l for l in stale.stdout.splitlines() if 'backed up' in l][:1],
    any('36.0 hours' in l for l in stale.stdout.splitlines() if 'backed up' in l))
ok_('...and where it went', 'nuc:8080' in stale.stdout)
ok_('...without blocking the rig', 'backed up' not in ' '.join(
    l for l in stale.stdout.splitlines() if l.startswith('FAIL') and 'blocking' in l))
with open(journal + '.synced', 'w') as fh:
    json.dump({'at': int(time.time() * 1000) - 20 * 60000, 'to': 'http://nuc:8080',
               'have': 12}, fh)
fresh = run(JOURNAL=journal)
eq('a backup twenty minutes old passes it',
   findings(fresh.stdout).get('offers backed up off the car'), True)
ok_('...saying so in minutes', any('20 min ago' in l for l in fresh.stdout.splitlines()))

# ...and a stamp AHEAD of this machine's clock, which is the ordinary state of
# a Pi before NTP answers — it has no clock of its own, boots in 1970 and jumps
# forward when the network arrives. That is the same condition, no network,
# under which the backup is most likely to be stale.
#
# The age was `max(0.0, now - at)`, so it clamped to zero and the line read
# "ok  offers backed up off the car   0 min ago" — a specific, confident
# number — over a copy nobody had reached for days. In that state the check
# could not fail at all: 0.0 < 24 always. Three stamps, because the clock being
# a few hours out, forty days out and fifty-five years out (which is a clock
# reading 1970) all produced the same reassuring zero.
for _label, _ahead in (('six hours', 6 * 3600000),
                       ('forty days', 40 * 86400000),
                       ('a clock still in 1970', 55 * 365 * 86400000)):
    with open(journal + '.synced', 'w') as fh:
        json.dump({'at': int(time.time() * 1000) + _ahead, 'to': 'http://nuc:8080',
                   'have': 12}, fh)
    _future = run(JOURNAL=journal)
    _line = [l for l in _future.stdout.splitlines() if 'backed up' in l]
    eq('a stamp ahead of the clock by %s is not called healthy' % _label,
       findings(_future.stdout).get('offers backed up off the car'), False)
    no_('...and no age is invented for it (%r)' % _line[:1],
        any('0 min ago' in l for l in _line))
    ok_('...it says it cannot tell', any('cannot tell' in l for l in _line))
    ok_('...and names the clock as the likely reason',
        'clock is almost certainly not set yet' in _future.stdout)
    no_('...so the report does not end by calling that rig fine',
        'All good.' in _future.stdout)
# Put the fresh stamp back: the checks below run against this same journal.
with open(journal + '.synced', 'w') as fh:
    json.dump({'at': int(time.time() * 1000) - 20 * 60000, 'to': 'http://nuc:8080',
               'have': 12}, fh)

# ...and a rig with the timer installed but no stamp yet, which is every rig
# for the first ten minutes after the update that introduced the stamp.
#
# The stamp is a NEWER record than the sync it describes, so its absence says
# nothing about whether the copy has ever been reached. Announcing that it had
# never been reached was a confident claim about the one thing on this rig that
# cannot be regenerated, made to a driver who had been backing up for months.
nostamp_dir = tempfile.mkdtemp()
nostamp = os.path.join(nostamp_dir, 'journal.jsonl')
open(nostamp, 'w').close()
timer_file = os.path.join(nostamp_dir, 'uberscan-sync.timer')
open(timer_file, 'w').close()
virgin = run(JOURNAL=nostamp, UBERSCAN_SYNC_TIMER=timer_file)
backup_line = [l for l in virgin.stdout.splitlines() if 'backed up' in l]
ok_('a timer with no stamp yet does not claim the copy has never been reached (%r)'
    % backup_line[:1],
    not any('never been reached' in l for l in backup_line))
ok_('...it says only that nothing has been recorded yet',
    any('no sync has been recorded yet' in l for l in backup_line))
ok_('...and says that is normal just after an update',
    'newer record than the sync itself' in virgin.stdout)
ok_('...naming the one command that settles it',
    'systemctl start uberscan-sync.service' in virgin.stdout)
ok_('...without blocking the rig', 'backed up' not in ' '.join(
    l for l in virgin.stdout.splitlines() if l.startswith('FAIL') and 'blocking' in l))
# ...while a rig with no sync set up at all still gets the other sentence.
unset = run(JOURNAL=nostamp)
ok_('a rig with no sync set up is still told how to set one up',
    any('install-sync.sh' in l for l in unset.stdout.splitlines() if 'backed up' in l))
# ...and is NOT told it is fine. The verdict used to be `not timer`, which is
# inverted with respect to the danger it is about: a rig with no sync at all
# passed and a rig half-way through setting one up failed. A Pi with a camera,
# a calibration and espeak but no copy of its journal anywhere printed "All
# good." — about the machine whose only record of every offer it has ever read
# is one SD card, in a vehicle.
ok_('...and a rig with no copy of its journal is not called healthy',
    any(l.startswith('FAIL') for l in unset.stdout.splitlines() if 'backed up' in l))
no_('...so the report does not end by calling that rig fine',
    'All good.' in unset.stdout)

# --- reading the journal is not the question the rig depends on --------------
#
# Every other line asks whether the journal can be READ. On an SD card
# remounted read-only — scan_pi.py names it outright as the classic Pi failure —
# reading is perfect: every row comes back and nothing is torn. The rig cannot
# record another offer for the rest of the shift, and sync.py then copies the
# same unchanged file and stamps the backup fresh, so the line above reports a
# healthy copy too. Two greens over a total, silent loss of the only permanent
# record.
#
# A journal inside a directory that does not exist isolates it: the file is
# simply absent, which is the ordinary first-boot case and reads as an empty
# journal, while appending is impossible.
_ro = run(JOURNAL='/nonexistent-dir-nobody-made/journal.jsonl')
_ro_seen = findings(_ro.stdout)
eq('a journal that cannot be appended to fails its own check',
   _ro_seen.get('the journal can be written'), False)
ok_('...even though reading it reports no trouble at all',
    any('rows readable, none torn' in l for l in _ro.stdout.splitlines()))
ok_('...and it blocks, because a rig that records nothing is not working slowly',
    'blocking' in _ro.stdout)
ok_('...naming what usually causes it',
    'read-only' in _ro.stdout)
ok_('...and warning that the backup will go on reporting success',
    'reporting success' in _ro.stdout)
# The ordinary rig is not accused by it.
eq('a journal that can be appended to passes',
   findings(run(JOURNAL=journal).stdout).get('the journal can be written'), True)

# ...and the probe does not bring the file it is asking about into existence.
#
# `open(p, 'a')` creates the file when it is absent, which is every first run
# on a fresh rig — the run this script's own docstring recommends — under a
# comment saying "it creates nothing that was not there". Run once with sudo,
# which most of the fix lines here begin with, and the journal is created
# root-owned in a user-owned directory, after which the scanner running as the
# driver cannot append to it: the preflight causing the fault it exists to
# find.
_fresh_dir = tempfile.mkdtemp()
_fresh = os.path.join(_fresh_dir, 'journal.jsonl')
_fresh_out = run(JOURNAL=_fresh)
no_('the preflight does not create the journal it is asking about',
    os.path.exists(_fresh))
eq('...and still says a row could be added',
   findings(_fresh_out.stdout).get('the journal can be written'), True)
ok_('...saying which question it answered (%r)'
    % [l for l in _fresh_out.stdout.splitlines() if 'can be written' in l][:1],
    any('no journal yet' in l for l in _fresh_out.stdout.splitlines()
        if 'can be written' in l))
# ...and a directory that will refuse the first row is still caught, which is
# the whole point of asking.
_locked_dir = tempfile.mkdtemp()
os.chmod(_locked_dir, 0o500)
try:
    _locked = run(JOURNAL=os.path.join(_locked_dir, 'journal.jsonl'))
    # Skipped when this process can write anywhere regardless of the mode,
    # which is what running as root does — and says so rather than passing
    # quietly on a check that could not have failed.
    if os.access(_locked_dir, os.W_OK):
        print('      (running as root: the unwritable-directory case cannot be '
              'posed on this machine)')
    else:
        eq('a journal whose directory refuses it fails the check',
           findings(_locked.stdout).get('the journal can be written'), False)
finally:
    os.chmod(_locked_dir, 0o700)

# ...and a card with no ROOM for the next row is caught too, which the probe
# above cannot do: opening for append allocates nothing, so on a full card it
# succeeds while the scanner's real append fails at the write with ENOSPC —
# and sync.py then finds nothing new, stamps the backup and exits 0. Two green
# lines over a record that has stopped. `grep statvfs` across the repository
# found nothing before this.
#
# Asked two ways. On a real filesystem far too small to hold a shift — a 64kB
# tmpfs, where the journal really does open for append — when this machine is
# allowed to mount one; and on every machine by handing the real doctor a
# statvfs that answers "nothing free", so the check can go red here even
# where nothing can be mounted.
_small_dir = tempfile.mkdtemp()
_mounted = subprocess.run(['mount', '-t', 'tmpfs', '-o', 'size=64k', 'tmpfs',
                           _small_dir], capture_output=True).returncode == 0
try:
    if not _mounted:
        print('      (cannot mount a tmpfs here: the small-card case runs on '
              'the stubbed statvfs below only)')
    else:
        _small = os.path.join(_small_dir, 'journal.jsonl')
        with open(_small, 'w') as _fh:
            _fh.write('{"v": 3, "id": "x", "seq": 1, "at": 1789000000000}\n')
        # The open's own outcome, not a literal True: this line once asserted
        # True after the open, so a card that refused the append crashed the
        # suite instead of failing here by name.
        try:
            with open(_small, 'a'):
                pass
            _opened = True
        except OSError as _e:
            print('      (the append open failed: %s)' % _e)
            _opened = False
        ok_('on a 64kB card the journal still opens for append', _opened)
        _small_out = run(JOURNAL=_small)
        eq('a card too small for a month of driving fails the write check',
           findings(_small_out.stdout).get('the journal can be written'), False)
        ok_('...saying how much is free',
            any('MB free' in l for l in _small_out.stdout.splitlines()
                if 'can be written' in l))
        ok_('...and blocks',
            'blocking' in _small_out.stdout)
finally:
    if _mounted:
        subprocess.run(['umount', _small_dir], capture_output=True)
    os.rmdir(_small_dir)

_FULL = ('import os, runpy, sys\n'
         'class _S(object):\n'
         '    f_bavail = 0\n'
         '    f_frsize = 4096\n'
         'os.statvfs = lambda p: _S()\n'
         'sys.argv = [%r]\n'
         'runpy.run_path(%r, run_name="__main__")\n'
         % (os.path.join(HERE, 'doctor.py'), os.path.join(HERE, 'doctor.py')))
_full = subprocess.run([sys.executable, '-c', _FULL], capture_output=True,
                       text=True, timeout=300,
                       env=dict(os.environ, JOURNAL=journal))
eq('a full card fails the write check though the journal opens for append',
   findings(_full.stdout).get('the journal can be written'), False)
ok_('...telling the driver not to make room by deleting the record',
    'never by deleting the journal' in _full.stdout)
# An ordinary machine's free space is printed, so a card that is filling can
# be watched filling — as a ceiling, because WEEK_BYTES is the floor on the
# rate and a real rig fills the room sooner than a replayed week did.
_room = [l for l in run(JOURNAL=journal).stdout.splitlines()
         if 'can be written' in l]
ok_('a card with room says how much', any('MB free' in l for l in _room))
ok_('...as at most that many weeks, WEEK_BYTES being a floor',
    any('at most about' in l for l in _room))

# A statvfs that fails is not a read-only card — the journal has just opened
# for append — and the fix line used to say it was, sending the driver to
# `mount` for a fault that is not there.
_NOSTAT = _FULL.replace("os.statvfs = lambda p: _S()",
                        "def _no(p):\n    raise OSError(5, 'no statvfs')\n"
                        "os.statvfs = _no")
_nostat = subprocess.run([sys.executable, '-c', _NOSTAT], capture_output=True,
                         text=True, timeout=300,
                         env=dict(os.environ, JOURNAL=journal))
eq('free space that cannot be asked fails the write check',
   findings(_nostat.stdout).get('the journal can be written'), False)
ok_('...without blaming a read-only card',
    'free space could not be asked' in _nostat.stdout
    and 'gone read-only' not in _nostat.stdout)

# The next step named is the autopilot, which aims, calibrates and scans on
# its own — not the three scripts it replaced.
ok_('the next step is the autopilot', 'autopilot.py' in big.stdout)
ok_('...and not the bare scan loop',
    not any('scan_pi.py' in l for l in big.stdout.splitlines()
            if l.strip().startswith('python3')))
ok_('...nor the three scripts it replaced',
    not any('calibrate.py' in l or 'preview.py' in l for l in big.stdout.splitlines()))

# --- slower is not broken --------------------------------------------------
#
# The distinction the whole report rests on. Forcing the slow path must change
# what is said and not what is refused: a rig spawning a tesseract per card
# reads every one of them correctly.
slow = run(UBERSCAN_TESSERACT='binary')
slow_seen = findings(slow.stdout)
ok_('forcing the binary is reported', slow_seen.get('reading engine') is False)
ok_('...and says which way round it is',
    'per read' in slow.stdout or 'half speed' in slow.stdout)
eq('...and blocks nothing that was not already blocked',
   blocking_count(slow.stdout), blocking_count(report.stdout))
eq('...so the exit code does not move', slow.returncode, report.returncode)

# ...and it is a real difference, not a report that says the same thing twice.
ok_('the two runs genuinely disagree about the engine',
    seen.get('reading engine') != slow_seen.get('reading engine'))

# Everything else it found is unchanged, so the fallback is not being blamed
# for anything else on the machine.
eq('nothing else changed with it',
   {k: v for k, v in slow_seen.items() if k != 'reading engine'},
   {k: v for k, v in seen.items() if k != 'reading engine'})

# --- the file the backup is copying, and whether it is still whole ----------
#
# The backup check above answers "did the copy machine hear from us". It cannot
# answer "is there anything left to copy": a line that will not parse is an
# offer that is gone, the file is append-only, nothing keeps a second copy of a
# line, and the copy machine faithfully receives the hole. One is what a power
# cut costs — the card loses power when the engine does — so this does not fail
# for one. It fails for more, because a number that is climbing is a card
# beginning to go, and the whole value of noticing is noticing while there is
# still something to copy off it.
import json as _json
import tempfile as _tempfile
import time as _time

_work = _tempfile.mkdtemp()
_NOW = int(_time.time() * 1000)


def _line(i, cut=None):
    row = _json.dumps({'v': 3, 'id': 'd%d' % i, 'seq': 1, 'at': _NOW - i * 1000,
                       'pay': 10.0, 'minutes': 20.0})
    return (row[:cut] if cut else row) + '\n'


def _journal(name, text):
    path = os.path.join(_work, name)
    open(path, 'w').write(text)
    return path


_whole = _journal('whole.jsonl', _line(0) + _line(1))
_one = _journal('one.jsonl', _line(0) + _line(1, cut=25) + _line(2))
_many = _journal('many.jsonl',
                 _line(0) + _line(1, cut=25) + _line(2, cut=25) + _line(3))

_CHECK = 'the journal file is whole'
_whole_seen = findings(run(JOURNAL=_whole).stdout)
ok_('the report says whether the journal itself is intact', _CHECK in _whole_seen)
eq('...and an intact one passes', _whole_seen.get(_CHECK), True)

_one_out = run(JOURNAL=_one)
_one_seen = findings(_one_out.stdout)
eq('one torn line does not fail the rig — that is what a power cut costs',
   _one_seen.get(_CHECK), True)
ok_('...but it is still reported rather than passed over (%r)'
    % [l for l in _one_out.stdout.splitlines() if _CHECK in l][:1],
    any(_CHECK in l and 'unreadable' in l for l in _one_out.stdout.splitlines()))

_many_out = run(JOURNAL=_many)
_many_seen = findings(_many_out.stdout)
eq('more than one is a card starting to fail, and fails the check',
   _many_seen.get(_CHECK), False)
ok_('...saying the offers cannot be got back',
    'cannot be recovered' in _many_out.stdout)
ok_('...and what to do about it while there is still time',
    'Copy' in _many_out.stdout and _many in _many_out.stdout)
# The rows that survived are still counted, so the driver can see what is left
# rather than only what is lost.
ok_('...alongside how much of the journal is still readable',
    any(_CHECK in l and 'readable' in l for l in _many_out.stdout.splitlines()))

# ...and the case that is not a hole but a wall. rows() returns [] for a file it
# could not open at all, which reads as "no offers yet" — so this check counted
# zero rows, found zero torn, and passed, on a journal nothing can read. The
# backup check above would have been saying the copy was reached minutes ago at
# the same time, because sync.py stamped it on the way out of the same empty
# list. A rig reporting itself healthy while nothing is being copied off it.
#
# Staged as a directory rather than a chmod: these suites are run as root often
# enough that a permission fixture would quietly stop testing anything.
_wall = os.path.join(_work, 'notafile.jsonl')
os.mkdir(_wall)
_wall_out = run(JOURNAL=_wall)
_wall_seen = findings(_wall_out.stdout)
eq('a journal nothing can read fails the check', _wall_seen.get(_CHECK), False)
ok_('...saying it could not be read, not that it was empty',
    'could not be read' in _wall_out.stdout)
ok_('...and that this is not an empty journal',
    'not an empty journal' in _wall_out.stdout)
ok_('...naming the file to look at', _wall in _wall_out.stdout)

# --- a clock corrected mid-shift leaves a fingerprint, and it is read --------
#
# The one fault in the journal that leaves no other trace. A Pi has no
# real-time clock and CLOCK_BELIEVABLE_AFTER covers the 1970 boot, but a clock
# that is merely WRONG — right year, hours out — passes every guard in the rig:
# the 2025 floor, `futureCeiling`'s whole day of slack, and an offers page that
# renders `at` in the viewer's timezone with complete confidence.
#
# It happened. A shift's 25 offers reached the journal stamped seven hours after
# they were really read, the offers page showed them at 4am, and the driver
# noticing was the only reason anybody knew. The rates survived — a duration
# card carries its own minutes, and on a delivery card `minutes_until` would
# make a seventeen-hour job that SANE_MINUTES refuses — so the money is
# protected and the clock is not.
#
# What is visible is the CORRECTION. The journal is append-only and written in
# order by one process, so `at` never goes backwards on a rig, and NTP fixes a
# fast clock by stepping it back. That step stays in the file.
_clock_dir = tempfile.mkdtemp()


def _clock_journal(name, rows):
    path = os.path.join(_clock_dir, name)
    with open(path, 'w') as fh:
        for r in rows:
            fh.write(json.dumps(r) + '\n')
    return path


def _crow(i, at):
    return {'v': 1, 'id': 'c%d' % i, 'seq': 1, 'at': at, 'pay': 10.0,
            'minutes': 20.0, 'miles': 5.0, 'perHour': 21.0, 'state': 'no',
            'whole': True, 'target': 25, 'band': 15, 'costPerMile': 0.3}


_cnow = int(time.time() * 1000)
# Seven hours fast for 25 offers, then NTP steps it back and the shift goes on.
_skewed = _clock_journal('skewed.jsonl',
                         [_crow(i, _cnow + 7 * 3600000 + i * 20000) for i in range(25)]
                         + [_crow(25 + i, _cnow + i * 20000) for i in range(15)])
_sk = run(JOURNAL=_skewed)
eq('a clock corrected mid-shift is caught',
   findings(_sk.stdout).get("the journal's stamps run forwards"), False)
_skline = [l for l in _sk.stdout.splitlines() if 'stamps run forwards' in l]
ok_('...saying how many rows are on the wrong side of it (%r)' % _skline[:1],
    any('15 rows stamped before' in l for l in _skline))
ok_('...and by how far the clock was out',
    any('7.1 hours' in l for l in _skline))
# The remedy has to say the thing a driver would otherwise get wrong: the file
# cannot be repaired, and it is the EARLIER rows that carry the wrong time.
ok_('...and that the file cannot be put right, being append-only',
    any('append-only' in l for l in _sk.stdout.splitlines()))

# ...and it is quiet on an ordinary shift, which is the half that makes it worth
# printing at all.
_clean = _clock_journal('clean.jsonl', [_crow(i, _cnow + i * 20000) for i in range(30)])
eq('an ordinary shift\'s stamps run forwards',
   findings(run(JOURNAL=_clean).stdout).get("the journal's stamps run forwards"), True)
# Rows from two writers landing seconds out of order (the owner's rig, 2 Dec:
# "16 rows stamped before a row written earlier, by up to 0.0 hours", blocking,
# its clock synchronised) are not a clock stepped back: said with their kinds,
# not blocking. A step past STAMP_SLACK_MS still blocks.
_nudge = _clock_journal('nudge.jsonl',
                        [_crow(i, _cnow + i * 20000) for i in range(10)]
                        + [{'v': 1, 'kind': 'took', 'id': 'c5', 'at': _cnow + 9 * 20000 - 45000}]
                        + [_crow(20 + i, _cnow + 200000 + i * 20000) for i in range(3)])
_nu = run(JOURNAL=_nudge)
_nuline = [l for l in _nu.stdout.splitlines() if 'stamps run forwards' in l]
eq('rows landing 45 s out of order are not a clock correction (%r)' % _nuline[:1],
   findings(_nu.stdout).get("the journal's stamps run forwards"), True)
ok_('...said, with the kind of row, so a pattern can be seen',
    any('1 within it' in l and 'took 1' in l for l in _nuline))
_step3 = _clock_journal('step3.jsonl',
                        [_crow(i, _cnow + i * 20000) for i in range(10)]
                        + [_crow(30 + i, _cnow + 9 * 20000 - 180000 + i * 20000) for i in range(3)])
_s3 = run(JOURNAL=_step3)
eq('a three-minute step back still blocks',
   findings(_s3.stdout).get("the journal's stamps run forwards"), False)
ok_('...naming the kind of row stepped back',
    any('offer 3' in l for l in _s3.stdout.splitlines() if 'stamps run forwards' in l))
# A row from before the clock was set is a DIFFERENT fault with its own
# handling, and every one of them would otherwise read as a step backwards.
_prentp = _clock_journal('prentp.jsonl',
                         [_crow(i, _cnow + i * 20000) for i in range(30)]
                         + [_crow(99, 1000)])
eq('a row from before the clock was set is not a step backwards',
   findings(run(JOURNAL=_prentp).stdout).get("the journal's stamps run forwards"), True)
# ...nor is the scanner's own account of itself. Its start row is written as
# the loop starts, on every boot, and after the engine cuts the power that is
# before NTP, on fake-hwclock's restored time: the last hourly save, earlier
# than the offers the shift before it ended on. A fix that arrives in that
# minute is a row too. Asked, they failed this check after every such boot,
# and the remedy blamed the EARLIER offers — which were right.
_shift0 = _cnow - 30 * 3600000
_saved = _shift0 + 137 * 60000          # the last save, eight minutes before the end


def _uprow(run, n, at, about, state):
    return {'v': 1, 'kind': 'up', 'id': 'up-%s-%d' % (run, n), 'seq': 1,
            'at': at, 'about': about, 'state': state}


_powercut = _clock_journal(
    'powercut.jsonl',
    [_uprow('5e1f0a2b3c4d', 1, _shift0, 'rig', 'start')]
    + [_crow(i, _shift0 + 300000 + i * 600000) for i in range(15)]
    + [_uprow('9b7c26d1e0f3', 1, _saved + 31000, 'rig', 'start'),
       _uprow('9b7c26d1e0f3', 2, _saved + 40000, 'gps', 'ok')]
    + [_crow(50 + i, _cnow - 7200000 + i * 600000) for i in range(3)])
eq('a boot\'s rows on fake-hwclock\'s restored time are not a step backwards',
   findings(run(JOURNAL=_powercut).stdout).get("the journal's stamps run forwards"), True)
# ...nor are the driver's own notes pulled back from the copy. sync.py's
# pull_notes hands the copy's marks, rules, typed and browser rows to this
# rig's ingest, which appends each verbatim with its ORIGINAL `at`, behind
# whatever the rig has written since. A tag made on the NucBox at night and
# pulled after the next afternoon's first offer is sixteen hours "before" it,
# and the check failed, blocking, blaming the Pi's clock.
_yday = _cnow - 20 * 3600000
_pulled = _clock_journal(
    'pulled.jsonl',
    [_crow(i, _yday + i * 600000) for i in range(10)]            # last night's shift
    + [_crow(20, _cnow - 3600000)]                               # today's first offer
    + [{'v': 1, 'kind': 'mark', 'at': _cnow - 17 * 3600000, 'id': 'c3',
        'accepted': True},
       {'v': 1, 'kind': 'rule', 'at': _cnow - 17 * 3600000 + 5000,
        'id': 'r1', 'rule': 'pass'},
       dict(_crow(90, _cnow - 17 * 3600000 + 9000), id='t90', typed=True),
       dict(_crow(91, _cnow - 17 * 3600000 + 12000), id='b91', browser=True)]
    + [_crow(21 + i, _cnow - 3000000 + i * 600000) for i in range(3)])
_pu = run(JOURNAL=_pulled)
eq('notes pulled back from the copy with older stamps are not a step backwards (%r)'
   % [l for l in _pu.stdout.splitlines() if 'stamps run forwards' in l][:1],
   findings(_pu.stdout).get("the journal's stamps run forwards"), True)
no_('...and add no blocking problem of their own',
    any('stamps run forwards' in l and l.startswith('FAIL')
        for l in _pu.stdout.splitlines()))
# ...while one of the rig's OWN offers stamped back among them is still caught:
# the skip is by who wrote the row, not by where it sits.
_pulled_back = _clock_journal(
    'pulled_back.jsonl',
    [_crow(i, _yday + i * 600000) for i in range(10)]
    + [_crow(20, _cnow - 3600000),
       {'v': 1, 'kind': 'mark', 'at': _cnow - 17 * 3600000, 'id': 'c3',
        'accepted': True},
       _crow(21, _cnow - 3 * 3600000)])
_pb = run(JOURNAL=_pulled_back)
eq('...but a scanner offer stamped backwards among them still fails',
   findings(_pb.stdout).get("the journal's stamps run forwards"), False)
ok_('...by the offer\'s step, not the note\'s',
    any('1 row stamped before' in l and '2.0 hours' in l
        for l in _pb.stdout.splitlines()))
# One row cannot be out of order with itself, and an empty file has nothing to
# be out of order — both must still print the line rather than skipping it, or
# a green report would be indistinguishable from an unasked question.
for _n, _rows in (('one.jsonl', [_crow(0, _cnow)]), ('none.jsonl', [])):
    eq('the line is printed even for %s' % _n,
       findings(run(JOURNAL=_clock_journal(_n, _rows)).stdout)
       .get("the journal's stamps run forwards"), True)

# --- how much of the recent journal carries a usable fix ----------------------
#
# The places report and When & where are worth the share of offer rows with
# `gpsOk` true, and nothing said when it fell: a GPS app that died mid-week was
# found weeks later in a report. The doctor now counts it, split by
# gps.usable()'s own refusals, over the seven days up to the newest offer.
_FIX = 'share of offers with a usable fix'


def _grow(i, at, ok, why=None):
    row = _crow(i, at)
    if ok is not None:
        row.update(lat=40.1, lon=-75.2, gpsOk=ok, gpsWhy=why)
    return row


_gps = _clock_journal(
    'gps.jsonl',
    # Ten from a fortnight ago with no position: outside the week, left out.
    [_grow(i, _cnow - 14 * 86400000 + i * 60000, None) for i in range(10)]
    + [_grow(100 + i, _cnow - 3 * 86400000 + i * 60000, True) for i in range(16)]
    + [_grow(200, _cnow - 2 * 86400000, False, 'rough'),
       _grow(201, _cnow - 2 * 86400000 + 60000, False, 'rough'),
       _grow(202, _cnow - 86400000, False, 'frozen'),
       _grow(203, _cnow - 3600000, None),
       # ...and rows that carry no fix of the rig's, which are not counted.
       dict(_grow(204, _cnow - 1800000, None), typed=True),
       dict(_grow(205, _cnow - 1700000, None), browser=True),
       {'v': 1, 'kind': 'mark', 'at': _cnow - 1600000, 'id': 'c100',
        'accepted': True},
       _uprow('5e1f0a2b3c4d', 1, _cnow - 1500000, 'gps', 'ok')])
_gp = run(JOURNAL=_gps)
_gpline = [l for l in _gp.stdout.splitlines() if _FIX in l]
ok_('the report says how much of the last week carries a usable fix (%r)' % _gpline[:1],
    _FIX in findings(_gp.stdout))
ok_('...counting the scanner\'s offers in the week only, split by refusal',
    any('20 offers, 80% with a usable fix (refused: 10% rough, 5% frozen; '
        '5% with no position)' in l for l in _gpline))
eq('...as figures, not a verdict: a rig with no GPS still reads every card',
   findings(_gp.stdout).get(_FIX), True)
eq('...and it adds nothing to the blocking count',
   blocking_count(_gp.stdout), blocking_count(run(JOURNAL=_clean).stdout))
_nogps = run(JOURNAL=_clock_journal('nogps.jsonl', [_crow(i, _cnow + i * 20000)
                                                    for i in range(4)]))
ok_('a week of offers with no GPS at all says so, rather than a refusal',
    any(_FIX in l and '4 offers, 0% with a usable fix (100% with no position)' in l
        for l in _nogps.stdout.splitlines()))
ok_('an empty journal still prints the line',
    any(_FIX in l and 'no offers' in l for l in
        run(JOURNAL=_clock_journal('none2.jsonl', [])).stdout.splitlines()))
# The whole live file was parsed twice, once for the torn-line count and again
# for the stamps. It is read once now, and every question asks the same rows.
_counter = os.path.join(_clock_dir, 'counted.py')
with open(_counter, 'w') as _fh:
    _fh.write(
        'import sys, io, contextlib\n'
        'sys.path.insert(0, %r)\n'
        'import journal as JR\n'
        'calls = []\n'
        '_orig = JR.Journal.rows\n'
        'def rows(self, *a, **k):\n'
        '    calls.append(1)\n'
        '    return _orig(self, *a, **k)\n'
        'JR.Journal.rows = rows\n'
        'import doctor\n'
        'with contextlib.redirect_stdout(io.StringIO()):\n'
        '    doctor.main()\n'
        'print("rows() read %%d time(s)" %% len(calls))\n' % HERE)
_cnt = subprocess.run([sys.executable, _counter], capture_output=True, text=True,
                      timeout=300, env=dict(os.environ, JOURNAL=_gps))
eq('the journal is parsed once for every check that reads it',
   _cnt.stdout.strip().splitlines()[-1:], ['rows() read 1 time(s)'])

# --- whether the camera can see, by the rig's own last word -------------------
#
# The owner's rig read once in 9.4 days, beating all the while, and nothing on
# any screen said so. The scanner now writes `camera` rows when it cannot see —
# a stalled feed, a box too dark to see a card arrive in — and when it can
# again; the preflight is what a driver runs when nothing works, so it says
# which.
def _cam(run, n, at, state, lasted, **extra):
    row = _uprow(run, n, at, 'camera', state)
    row.update(forSeconds=lasted, **extra)
    return row


# The camera's word stands only while a scanner runs to stand by it, which the
# preflight reads off /proc. These stand in for it: one machine with the
# scanner running as the autopilot execs it, and one with nothing scanning but
# two things that mention it — an editor with the file open, and the suites
# driving the loop in-process.
def _proc(name, cmdlines):
    root = os.path.join(_clock_dir, name)
    for pid, argv in cmdlines.items():
        os.makedirs(os.path.join(root, str(pid)))
        with open(os.path.join(root, str(pid), 'cmdline'), 'wb') as fh:
            fh.write(b'\0'.join(argv) + b'\0')
    os.makedirs(os.path.join(root, 'self'), exist_ok=True)
    return root


_PROC_ON = _proc('proc_on', {4242: [b'/usr/bin/python3',
                                    b'/home/pi/Uber_Scan/rpi/scan_pi.py',
                                    b'--json', b'--speak']})
_PROC_OFF = _proc('proc_off', {77: [b'vim', b'rpi/scan_pi.py'],
                               78: [b'python3', b'rpi/test_loop.py']})

_r1 = '7a1b2c3d4e5f'
# Taken here rather than reusing the clock section's: preflights have run since
# it was, and an age in whole minutes is what is being checked.
_camnow = int(time.time() * 1000)
_seeing_rows = [_uprow(_r1, 1, _camnow - 3600000, 'rig', 'start'),
                _crow(700, _camnow - 3000000)]
_ok_run = run(JOURNAL=_clock_journal('cam_ok.jsonl', _seeing_rows),
              UBERSCAN_PROC=_PROC_ON)
eq('a rig that has said nothing about its camera passes',
   findings(_ok_run.stdout).get('the camera can see'), True)

_stalledj = _clock_journal('cam_stalled.jsonl', _seeing_rows + [
    _cam(_r1, 2, _camnow - 7200000 + 6000, 'stalled', 6)])
_stalled = run(JOURNAL=_stalledj, UBERSCAN_PROC=_PROC_ON)
eq('a camera the rig last called stalled fails',
   findings(_stalled.stdout).get('the camera can see'), False)
_stline = [l for l in _stalled.stdout.splitlines() if 'camera can see' in l]
ok_('...saying stalled, and for how long (%r)' % _stline[:1],
    any('stalled' in l and 'for 2.0 hours' in l for l in _stline))
ok_('...with the cable as the fix if it keeps coming back',
    'ribbon cable' in _stalled.stdout)
eq('...and blocks nothing: the rig restarts a stalled camera itself',
   blocking_count(_stalled.stdout), blocking_count(_ok_run.stdout))

# Written a minute after the box went dark, which is the hold: ten minutes ago
# by the row, eleven by the dark.
_darkj = _clock_journal('cam_dark.jsonl', _seeing_rows + [
    _cam(_r1, 2, _camnow - 600000, 'dark', 60, bright=1.6)])
_dark = run(JOURNAL=_darkj, UBERSCAN_PROC=_PROC_ON)
eq('a box the rig last called dark fails',
   findings(_dark.stdout).get('the camera can see'), False)
_dkline = [l for l in _dark.stdout.splitlines() if 'camera can see' in l]
# Too dark to be SURE: a lit dark-mode screen under the gain's bar still moves
# the motion gate when a card lands on it, and the box cannot tell it from a
# light one, which does not — see the note under STALL_SAY in scan_pi.py.
ok_('...saying too dark to be sure of seeing a card arrive, what it read, and '
    'for how long — from when it began, not when it was written (%r)' % _dkline[:1],
    any('too dark to be sure' in l and '1.6 of 255' in l and 'for 11 min' in l
        for l in _dkline))
# The box cannot tell a phone missing from a phone turned down, so neither can
# the remedy: both, and the brightness first among them.
ok_('...with a fix for a dim phone as well as a missing one',
    'turn its brightness up' in _dark.stdout and 'in the mount' in _dark.stdout)
eq('...and blocks nothing either: a phone in a pocket is not a broken rig',
   blocking_count(_dark.stdout), blocking_count(_ok_run.stdout))

eq('a camera that can see again passes',
   findings(run(JOURNAL=_clock_journal('cam_back.jsonl', _seeing_rows + [
       _cam(_r1, 2, _camnow - 600000, 'stalled', 6),
       _cam(_r1, 3, _camnow - 500000, 'seeing', 0)]),
       UBERSCAN_PROC=_PROC_ON).stdout).get('the camera can see'),
   True)
# The word is the PROCESS's. A stalled camera ends in a restart, and the new
# run's start is where the old run's account stops — its camera has not been
# called stalled by anything still running.
eq('...and so does one whose run has ended since: the word was that process\'s',
   findings(run(JOURNAL=_clock_journal('cam_restarted.jsonl', _seeing_rows + [
       _cam(_r1, 2, _camnow - 600000, 'stalled', 6),
       _uprow(_r1, 3, _camnow - 590000, 'rig', 'restart'),
       _uprow('0f9e8d7c6b5a', 1, _camnow - 560000, 'rig', 'start')]),
       UBERSCAN_PROC=_PROC_ON).stdout)
   .get('the camera can see'), True)
eq('...as does one stopped cleanly since',
   findings(run(JOURNAL=_clock_journal('cam_stopped.jsonl', _seeing_rows + [
       _cam(_r1, 2, _camnow - 600000, 'dark', 60, bright=1.0),
       _uprow(_r1, 3, _camnow - 500000, 'rig', 'stop')]),
       UBERSCAN_PROC=_PROC_ON).stdout)
   .get('the camera can see'), True)
# ...and one that ended with neither: the engine's power cut writes no stop,
# and with nothing started since, the dead run's word was read as now — a
# camera "stalled for 2.0 hours" here, across however long the Pi was off,
# and the cable as the fix for a scanner that would not start. With nothing
# scanning, the word is that run's last and not the camera's now.
# ...and under a name that claims nothing: "ok  the camera can see  not asked"
# was a pass mark beside a question nobody had put.
_gone = run(JOURNAL=_stalledj, UBERSCAN_PROC=_PROC_OFF)
_gonef = findings(_gone.stdout)
eq('a stall from a run that ended with no stop, and nothing scanning since — an '
   'editor with scan_pi.py open, or the suites driving the loop, being no '
   'scanner — fails nothing, and is not said as a camera that can see',
   (_gonef.get('whether the camera can see'), _gonef.get('the camera can see')),
   (True, None))
_goneline = [l for l in _gone.stdout.splitlines() if 'camera can see' in l]
ok_('...saying what that run last said, with no age (%r)' % _goneline[:1],
    any('not asked' in l and 'had stalled' in l and ' for ' not in l
        for l in _goneline))
_noproc = findings(run(JOURNAL=_stalledj,
                       UBERSCAN_PROC=os.path.join(_clock_dir, 'no-such-proc')).stdout)
eq('...and a machine with no /proc to read has no scanner on it either',
   (_noproc.get('whether the camera can see'), _noproc.get('the camera can see')),
   (True, None))
# An age only off a clock that was set: a row written before NTP is not "for
# 29,000 days".
_preclock = run(JOURNAL=_clock_journal('cam_preclock.jsonl', [
    _uprow(_r1, 1, 25000, 'rig', 'start'), _cam(_r1, 2, 31000, 'stalled', 6)]),
    UBERSCAN_PROC=_PROC_ON)
_pcline = [l for l in _preclock.stdout.splitlines() if 'camera can see' in l]
ok_('a stall stamped before the clock was set says so rather than an age (%r)'
    % _pcline[:1], any('clock cannot place' in l for l in _pcline))

# ...and a preflight that cannot work the age out says so on the camera's line.
# The age is the scanner's own rule, so asking it imports scan_pi, and run
# under a python without the scanner's modules — here a cv2 that will not
# import — that failure came out as "the journal file is whole: FAIL", the
# wrong line, and "the journal can be written" was never asked.
_nocv = tempfile.mkdtemp()
with open(os.path.join(_nocv, 'cv2.py'), 'w') as _fh:
    _fh.write("raise ImportError('no cv2 for this python')\n")
_nocvrun = run(JOURNAL=_stalledj, UBERSCAN_PROC=_PROC_ON,
               PYTHONPATH=_nocv + os.pathsep + os.environ.get('PYTHONPATH', ''))
_nocvf = findings(_nocvrun.stdout)
_nocvline = [l for l in _nocvrun.stdout.splitlines() if 'camera can see' in l]
eq('a camera\'s age this python cannot work out fails the camera\'s line and '
   'no other: the journal still whole, and still asked whether it can be '
   'written (%r)' % _nocvline[:1],
   (_nocvf.get('the camera can see'), any('could not be asked' in l for l in _nocvline),
    _nocvf.get('the journal file is whole'), 'the journal can be written' in _nocvf),
   (False, True, True, True))

import shutil as _shutil
_shutil.rmtree(_clock_dir, ignore_errors=True)
_shutil.rmtree(_nocv, ignore_errors=True)
_shutil.rmtree(_work, ignore_errors=True)

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d preflight checks passed' % ok)
sys.exit(1 if bad else 0)
