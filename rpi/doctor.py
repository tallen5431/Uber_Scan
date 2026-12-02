#!/usr/bin/env python3
"""Check everything the Pi scanner needs, and say exactly how to fix what is missing.

    python3 rpi/doctor.py

Worth running first on a fresh Pi. Each failure prints the command that fixes
it, so a headless setup does not turn into a guessing game.
"""

import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
sys.path.insert(0, HERE)

results = []

# How much room the journal needs before the preflight calls a card full, in
# weeks of driving at journal.WEEK_BYTES. See the free-space check in main().
FREE_WEEKS = 4

# How far a row may be stamped behind one written before it and still be read
# as rows landing out of order rather than the clock stepped back. See the
# stamps-forward check in main().
STAMP_SLACK_MS = 120000


def check(name, ok, detail='', fix=''):
    results.append((name, ok, detail, fix))
    print('%s  %-34s %s' % ('ok  ' if ok else 'FAIL', name, detail))
    if not ok and fix:
        print('      fix: %s' % fix)
    return ok


def scanner_running():
    """Whether a scanner is running on this machine.

    Read off /proc, where every process's command line is: the autopilot execs
    `python3 rpi/scan_pi.py`, so the scanner is the python whose script is that
    file — and not an editor that has it open. UBERSCAN_PROC stands in for
    /proc, the way UBERSCAN_SYNC_TIMER stands in for the timer, so the answer
    can be checked on a machine with no scanner running. Nothing found there is
    no: a machine without a /proc has no scanner of this rig's on it either.
    """
    proc = os.environ.get('UBERSCAN_PROC') or '/proc'
    try:
        pids = [p for p in os.listdir(proc) if p.isdigit()]
    except OSError:
        return False
    for pid in pids:
        try:
            with open(os.path.join(proc, pid, 'cmdline'), 'rb') as fh:
                argv = fh.read().split(b'\0')
        except OSError:
            continue
        if (len(argv) > 1 and b'python' in os.path.basename(argv[0])
                and os.path.basename(argv[1]) == b'scan_pi.py'):
            return True
    return False


def rig_age_ms(stamp_ms, now_ms):
    """How long before `now_ms` a journal stamp was, or None where the clock
    cannot say — scan_pi.age_ms, on the journal's milliseconds. Its rule, not a
    copy of it: server.js's clockAge is the same rule for the server's side.
    Imported here and not at the top, because a preflight on a Pi that cannot
    import the scanner has its own lines above to say so; this is only asked
    with a scanner running. That scanner is another process, and may be
    another python: an import that fails here is said on the camera's own
    line, by the try round it."""
    import scan_pi as SP
    return SP.age_ms(stamp_ms / 1000.0, now_ms / 1000.0)


def check_import(module, package, apt=True):
    try:
        m = __import__(module)
        version = getattr(m, '__version__', '')
        return check(module, True, version)
    except ImportError as e:
        fix = ('sudo apt install -y %s' % package) if apt else ('pip3 install %s --break-system-packages' % package)
        return check(module, False, str(e), fix)


def main():
    print('Uber Scan — Pi scanner preflight\n')

    check_import('numpy', 'python3-numpy')
    has_cv2 = check_import('cv2', 'python3-opencv')
    has_pytesseract = check_import('pytesseract', 'pytesseract', apt=False)

    binary = shutil.which('tesseract')
    check('tesseract binary', bool(binary), binary or 'not on PATH',
          'sudo apt install -y tesseract-ocr')

    if binary:
        try:
            out = subprocess.run([binary, '--version'], capture_output=True, text=True, timeout=10)
            check('tesseract runs', out.returncode == 0, out.stdout.splitlines()[0] if out.stdout else '')
        except Exception as e:
            check('tesseract runs', False, str(e))

    # Which of the two reading paths this machine will actually use.
    #
    # Both work and both read identically; one is about twice as quick, because
    # it does not re-load the LSTM model before every card. The fallback is
    # silent by design — a rig that reads slowly is working — which is exactly
    # why a preflight should say so. Without this the only symptom is a `ms`
    # column in the journal that is twice what it should be, months later.
    if has_cv2 and has_pytesseract:
        try:
            import pipeline as PL
            kept = bool(PL._tess_lib())
            check('reading engine', kept,
                  'kept in this process (about twice as fast)' if kept
                  else 'spawning a tesseract per read — roughly half speed',
                  'sudo apt install -y tesseract-ocr   # brings libtesseract, '
                  'which is what this uses')
        except Exception as e:
            check('reading engine', False, str(e))

    # RAM for the things that are stale two frames later.
    #
    # The live view is written up to thirty times a second and the OCR staging
    # image once per read. On /dev/shm that is free; on the SD card it is about
    # 5GB an hour onto the one component in the rig that wears out, and nothing
    # anywhere would say so — the fallback is deliberate and silent, because a
    # rig with no RAM disk should still scan.
    try:
        import handoff as HO
        on_ram = HO._dir() != HO.HERE
        check('scratch space', on_ram,
              HO._dir() + '  (frames and OCR images stay out of the SD card)'
              if on_ram else
              'no writable /dev/shm — frames go to the SD card, ~5GB an hour',
              'check /dev/shm is mounted and writable')
    except Exception as e:
        check('scratch space', False, str(e))

    espeak = shutil.which('espeak-ng')
    check('espeak-ng (only for --speak)', bool(espeak), espeak or 'not installed',
          'sudo apt install -y espeak-ng')

    # The backup: when the copy machine last answered. Without this a copy
    # that rebooted, or dropped off the VPN, looked exactly like a car out of
    # range — every tick "did not answer" under --quiet, exit 0, a healthy
    # looking timer — and nothing anywhere said how old the last backup was.
    # sync.py stamps `<journal>.synced` on every run that reaches the copy.
    try:
        import journal as JR
        import sync as SY
        journal_path = os.environ.get('JOURNAL') or JR.DEFAULT_PATH
        last = SY.last_synced(journal_path)
        # Overridable for the same reason UBERSCAN_HANDOFF_DIR is: this branch
        # is the one that misreported a working backup, and a check that can
        # only be exercised on a machine with the timer actually installed is a
        # check nothing runs until it is wrong again.
        timer = os.path.exists(os.environ.get('UBERSCAN_SYNC_TIMER')
                               or '/etc/systemd/system/uberscan-sync.timer')
        if last is None:
            # "No stamp" is not "never reached", and saying so cost a rig an
            # afternoon: the stamp file is newer than the sync itself, so on a
            # rig that had been backing up happily for months the first doctor
            # run after an update announced that the copy had never been
            # reached. It had. Nothing had written the stamp yet.
            #
            # The rig cannot tell the two apart from here — there is no record
            # older than the record itself — so it says what it actually knows
            # and what makes it true, rather than picking the alarming reading.
            # FALSE either way, and the two details stay exactly as they were.
            # The verdict used to be `not timer`, which is inverted with respect
            # to the danger it is about: a rig with NO sync at all passed, and a
            # rig half-way through setting one up failed. So a Pi with a camera,
            # a calibration and espeak but no copy of its journal anywhere
            # printed "All good." — about the machine whose only record of every
            # offer it has ever read is one SD card, in a vehicle.
            #
            # What the rig genuinely cannot tell apart is WHY there is no stamp,
            # and that distinction is kept: the detail and the fix still say
            # which of the two it is looking at. What is no longer claimed is
            # that either of them is fine.
            check('offers backed up off the car', False,
                  'no sync set up — see tools/install-sync.sh' if not timer
                  else 'the timer is installed, but no sync has been recorded yet',
                  '' if not timer else
                  'normal for the first ten minutes after an update — this is a '
                  'newer record than the sync itself. To fill it in now: '
                  'sudo systemctl start uberscan-sync.service, then run this '
                  'again. If it still says this, run python3 rpi/sync.py --to '
                  '<the copy machine> and read what it says.')
        elif last['at'] > JR.now_ms():
            # A stamp ahead of this machine's clock, which is not a strange
            # state on this rig: the Pi has no clock of its own, boots in 1970
            # and jumps forward when the network arrives — and that is the same
            # condition, no network, under which the backup is most likely to
            # be stale. fake-hwclock restoring a pre-shutdown time after the
            # engine cut power does it too.
            #
            # This was `hours = max(0.0, now - at)`, so the age clamped to zero
            # and the line read "ok  offers backed up off the car   0 min ago,
            # to http://nuc.lan:8080" — a specific, confident number — over a
            # copy nobody had reached for days. Measured: a real four-day-old
            # stamp reports 96.0 hours with the clock right and "0 min ago"
            # with the clock five days behind. In that state the check could
            # not fail at all, because 0.0 < 24 always.
            #
            # Said rather than guessed, like the `last is None` branch above:
            # every other place in this repo that turns the Pi's clock into a
            # judgement guards it first, and this is the only verdict about the
            # one artefact that cannot be regenerated.
            check('offers backed up off the car', False,
                  'cannot tell — the stamp is ahead of this machine\'s clock, '
                  'so the backup\'s age cannot be worked out (to %s)'
                  % (last.get('to') or '?'),
                  'the clock is almost certainly not set yet — a Pi has none of '
                  'its own and boots in 1970. Give it a network, wait for NTP, '
                  'and run this again; if the clock is right, the copy machine '
                  'stamped a time in the future and its own clock is wrong.')
        else:
            hours = (JR.now_ms() - last['at']) / 3600000.0
            check('offers backed up off the car', hours < 24,
                  '%s ago, to %s' % (
                      ('%d min' % round(hours * 60)) if hours < 1 else '%.1f hours' % hours,
                      last.get('to') or '?'),
                  'the copy machine has not been reached for %.0f hours — is its '
                  'server running, and is it on the VPN?' % hours)
    except Exception as e:                                    # noqa: BLE001
        check('offers backed up off the car', False, str(e))

    # ...and whether the file the backup is copying is still whole.
    #
    # A line that will not parse is an offer that is gone. The journal is
    # append-only, nothing keeps a second copy of a line, and no amount of
    # syncing gets it back — the copy machine faithfully receives the hole.
    #
    # One is what a power cut costs, and the card loses power when the engine
    # does, so this does not fail for one. It fails for more, because a number
    # that is climbing is a card beginning to go, and the whole value of
    # noticing is noticing while there is still something to copy off it.
    try:
        import journal as JR
        journal_path = os.environ.get('JOURNAL') or JR.DEFAULT_PATH
        log = JR.Journal(journal_path)
        # Read once, for every question below. It was read twice, here and
        # again for the stamps, and rows() parses the whole live file each
        # time: on a Pi Zero 2 W that is the slow part of this script.
        rows = log.rows()
        kept = len(rows)
        if log.unreadable:
            # Nothing may be concluded from a count of zero here. This branch
            # exists because the count IS zero and the two previous readers of
            # it — this check and sync.py — both read that as "a quiet week".
            check('the journal file is whole', False,
                  'could not be read at all (%s)' % log.unreadable,
                  'this is not an empty journal, it is a journal nothing can '
                  'read — and until it can be, nothing is being backed up '
                  'either. Check %s: ls -l %s' % (journal_path, journal_path))
        else:
            check('the journal file is whole', log.torn <= 1,
                  ('%d row%s readable, none torn' % (kept, '' if kept == 1 else 's'))
                  if not log.torn else
                  '%d row%s readable, %d line%s unreadable'
                  % (kept, '' if kept == 1 else 's',
                     log.torn, '' if log.torn == 1 else 's'),
                  'those offers are gone and cannot be recovered — the file is '
                  'append-only and nothing keeps a second copy of a line. One is '
                  'what a power cut costs; this many is a card starting to fail. '
                  'Copy %s somewhere else now, then check the card.' % journal_path)
        # ...and whether the stamps on those rows run FORWARDS.
        #
        # This is the one fault in the journal that leaves no other trace. A Pi
        # has no real-time clock; it boots in 1970 and steps to real time when
        # the network arrives, and CLOCK_BELIEVABLE_AFTER exists for that. What
        # it does not cover is a clock that is merely WRONG — plausible, in the
        # right year, and hours out. Every guard in the rig passes it:
        # `CLOCK_BELIEVABLE_AFTER` wants 2025, `futureCeiling` in server.js
        # allows a whole day of slack, and the offers page renders whatever
        # `at` says in the viewer's own timezone with complete confidence.
        #
        # This happened. A shift's 25 offers reached the journal stamped
        # 08:00-08:09 UTC when they were really read at about 01:00, seven hours
        # earlier; the offers page showed them at 4am, faithfully, and the
        # driver's own report is the only reason anybody knew. On duration cards
        # the rates survive it — they carry their own minutes. On a deadline
        # card they do not, and this said "the money is protected and the clock
        # is not", which is true of the seven hours that happened and false of
        # a smaller error. Measured on the real parser at the seed settings, a
        # DoorDash card of $10.86, 7.4 mi, "Deliver by 9:15 PM", read at 8:30
        # PM: 45 minutes, $11.52/hr, PASS. The same card with the clock fast by
        # 30 minutes is 15 minutes, $34.56/hr, a confident GO with no doubt
        # reason. Fast by 21-24 minutes it is CLOSE CALL, by 25-39 a GO, and
        # only from 40 does a doubt reason (speed, then time) refuse it; the
        # +7 hours is refused as time, a seventeen-hour job. So a small clock
        # error can print a wrong GO on a deadline card, with nothing on the
        # panel saying so.
        #
        # The owner has chosen not to build a guard against that. What this
        # check does is find the backwards step NTP leaves once the clock is
        # corrected — afterwards, not at the moment the card is on screen.
        #
        # What CAN be seen is the correction. The journal is append-only and
        # written by one process in order, so `at` never goes backwards on a rig
        # — and NTP fixes a fast clock by stepping it back. That step is a
        # permanent fingerprint in the file, and it says both that the clock was
        # wrong and by how much, long after the fact.
        #
        # Not run on the copy machine, where a backwards step is ordinary: the
        # sync sends archives oldest-first, so a `--all` into a copy that already
        # holds newer rows appends older ones after them, legitimately.
        if not log.unreadable:
            import sync as _SY
            peak, back, worst = 0, 0, 0.0
            nudged, nudged_kinds, back_kinds = 0, {}, {}
            for r in rows:
                at = r.get('at') if isinstance(r, dict) else None
                if not isinstance(at, (int, float)) or isinstance(at, bool):
                    continue
                # Rows from before the clock was set are a different fault with
                # its own handling, and every one of them would read as a step.
                # The threshold is `rpi/sync.py`'s, not a fourth copy of the date.
                if at < _SY.CLOCK_BELIEVABLE_AFTER:
                    continue
                # ...and the scanner's own up rows are not asked either. The
                # start row is written the moment the loop starts, on every
                # boot, which on a Pi whose engine cut its power is before NTP
                # and on fake-hwclock's restored time — the last hourly save,
                # earlier than the rows the shift before it ended on. Asked,
                # it failed this check after every such boot and the remedy
                # blamed the EARLIER offers, which were right. Measured on a
                # journal whose last save was 22:17 and last offer 22:25: "no
                # row is stamped before one written earlier" without the start
                # row, "1 row stamped before a row written earlier, by up to
                # 0.1 hours" with it. The question here is the offers' times,
                # and an up row is not an offer.
                if r.get('kind') == 'up':
                    continue
                # ...nor the driver's own notes, which this rig's scan loop
                # did not write and whose `at` is not this rig's clock at the
                # moment of appending. sync.py's pull_notes fetches the copy's
                # marks, rules, typed and browser rows (the filter
                # /api/journal/notes uses, the same four here) and hands them
                # to this rig's ingest, which appends each verbatim with its
                # ORIGINAL stamp, after whatever the rig wrote since. A tag
                # made on the NucBox at 23:30 and pulled the next afternoon,
                # behind that afternoon's first offer, read as "1 row stamped
                # before a row written earlier, by up to 16.0 hours", blocking,
                # and the remedy blamed the Pi's clock. It stayed until the
                # file rolled, since the whole live file is walked. Skipped
                # before `peak`, too, so a note cannot raise the bar the next
                # offer is held to. The rig's own offers, which are what the
                # clock question is about, are still every one asked.
                if (r.get('kind') in ('mark', 'rule') or r.get('typed') is True
                        or r.get('browser') is True):
                    continue
                if peak and at < peak - 1000:
                    kind = str(r.get('kind') or 'offer')
                    if peak - at <= STAMP_SLACK_MS:
                        nudged += 1
                        nudged_kinds[kind] = nudged_kinds.get(kind, 0) + 1
                    else:
                        back += 1
                        back_kinds[kind] = back_kinds.get(kind, 0) + 1
                        worst = max(worst, (peak - at) / 3600000.0)
                peak = max(peak, at)
            # SECONDS ARE NOT A CLOCK CORRECTION (the owner's rig, 2 Dec 2026,
            # before a shift: "16 rows stamped before a row written earlier,
            # by up to 0.0 hours", blocking, with the clock synchronised). Under
            # STAMP_SLACK_MS the step is rows from two writers landing a few
            # seconds out of order, not NTP pulling a wrong clock back: the
            # fault this check is for (a +7 hours clock, a wrong GO on a
            # deadline card) is hours, and a two-minute step moves no verdict
            # a driver would see. Those are said, with their kinds, and do not
            # block; a step past it still does.
            def _kinds(d):
                return ', '.join('%s %d' % (k, d[k]) for k in sorted(d, key=lambda k: (-d[k], k)))
            check('the journal\'s stamps run forwards', back == 0,
                  ('no row is stamped before one written earlier'
                   + ('' if not nudged else
                      ' by more than %d s (%d within it, rows landing out of order: %s)'
                      % (STAMP_SLACK_MS // 1000, nudged, _kinds(nudged_kinds))))
                  if not back else
                  '%d row%s stamped before a row written earlier, by up to '
                  '%.1f hours (%s)' % (back, '' if back == 1 else 's', worst, _kinds(back_kinds)),
                  'the clock was corrected while the rig was scanning, so the '
                  'offers written BEFORE that moment carry a time up to %.1f '
                  'hours away from when they were really read. Nothing can put '
                  'it right in the file — it is append-only — but the rows are '
                  'identifiable: everything stamped later than the row that '
                  'follows it. Give the Pi a network before a shift and let NTP '
                  'land before scanning starts.' % worst)

            # ...and how many of the recent offers carry a position anything
            # may be drawn or compared from.
            #
            # The places report, When & where, Offers around you and every
            # GPS-timed figure are worth exactly the share of offer rows with
            # `gpsOk` true, and nothing says when that share falls: a GPS app
            # that dies mid-week, a receiver that freezes, a backoff that
            # never came back (gps-backoff-never-resets). The panel shows the
            # live fix, which nobody reviews afterwards; the hole was found
            # weeks later, in a report, when the next shift's could still
            # have been kept. This is the count, split by gps.usable()'s own
            # one-word refusals, so a week gone rough reads differently from
            # a week with no position at all.
            #
            # The scanner's offers only — kindless, not typed, not from a
            # browser, which carry no fix of the rig's — over the seven days
            # up to the NEWEST of them rather than up to now: on a clock not
            # yet set, or a rig parked for a fortnight, "the last week" from
            # now is empty and says nothing. A row with no answer at all is
            # "no position": no --gps, no reply, or `keepPlaces` off, which
            # is a choice and cannot be told from the rest here. So the line
            # gives figures, not a verdict, and its name claims nothing; not
            # blocking either way, as a rig with no GPS still reads every card.
            try:
                offers = [r for r in rows
                          if isinstance(r, dict) and not r.get('kind')
                          and r.get('typed') is not True
                          and r.get('browser') is not True
                          and isinstance(r.get('at'), (int, float))
                          and not isinstance(r.get('at'), bool)
                          and r['at'] >= _SY.CLOCK_BELIEVABLE_AFTER]
                if not offers:
                    check('share of offers with a usable fix', True,
                          'no offers on a set clock in this journal yet')
                else:
                    newest = max(r['at'] for r in offers)
                    week = [r for r in offers if r['at'] >= newest - 7 * 86400000]
                    usable, refused, none = 0, {}, 0
                    for r in week:
                        if r.get('gpsOk') is True:
                            usable += 1
                        elif r.get('gpsOk') is False:
                            why = r.get('gpsWhy') or 'unjudged'
                            refused[why] = refused.get(why, 0) + 1
                        else:
                            none += 1
                    n = len(week)

                    def pct(k):
                        return '%d%%' % round(100.0 * k / n)
                    parts = ['%s %s' % (pct(k), why) for why, k in
                             sorted(refused.items(), key=lambda kv: (-kv[1], kv[0]))]
                    tail = []
                    if parts:
                        tail.append('refused: ' + ', '.join(parts))
                    if none:
                        tail.append('%s with no position' % pct(none))
                    check('share of offers with a usable fix', True,
                          'the 7 days to the newest offer: {:,} offer{}, {} with '
                          'a usable fix{}'.format(
                              n, '' if n == 1 else 's', pct(usable),
                              ' (%s)' % '; '.join(tail) if tail else ''))
            except Exception as e:                            # noqa: BLE001
                check('share of offers with a usable fix', False,
                      'could not be counted (%s: %s)' % (type(e).__name__, e))

            # ...and whether the camera can see, by the rig's own last word.
            #
            # The rig was blind for a whole shift and nothing said so: one
            # read in 9.4 days, the heartbeat beating throughout, the panel
            # saying "scanner reading". The scanner now writes `camera` up rows
            # when it stops being able to see — a stalled feed, or a box too
            # dark for it to be sure of seeing a card arrive — and when it can
            # again, and this reads the newest of them. Only the newest RUN's:
            # a start or a stop ends what the run before it said, because the
            # camera's word is about a process.
            #
            # ...and only while a scanner is running to stand by it. A run the
            # engine's power cut writes no stop, and with nothing started since,
            # its word was read as now: a camera stalled "for" every hour the Pi
            # had been off, and the remedy for a camera on a rig whose trouble
            # was that the scanner would not start. So with nothing scanning
            # the camera is not asked about at all, and the line says so under
            # a name that claims nothing — "ok  the camera can see  not asked"
            # was a pass mark over a question nobody had put — with what a run
            # that ended with no stop last said, and no age.
            #
            # Not blocking either way: too dark to be sure can as well be a
            # phone in the driver's pocket as a fault, and a stalled camera is
            # restarted by the rig itself.
            #
            # In a try of its own. The age is the scanner's rule, which means
            # importing scan_pi (see rig_age_ms), and a preflight run under a
            # python that cannot was reported as "the journal file is whole:
            # FAIL" — the wrong line — and took "the journal can be written"
            # below with it.
            try:
                said = None
                for r in rows:
                    if not isinstance(r, dict) or r.get('kind') != 'up':
                        continue
                    if r.get('about') == 'camera':
                        said = r
                    elif r.get('about') == 'rig' and r.get('state') in ('start', 'stop'):
                        said = None
                state = (said or {}).get('state')
                if not scanner_running():
                    check('whether the camera can see', True,
                          'not asked — nothing is scanning%s' % (
                              '; its last run ended with no stop, saying %s'
                              % ('the camera had stalled' if state == 'stalled'
                                 else 'its box was too dark to be sure of '
                                      'seeing a card arrive')
                              if state in ('stalled', 'dark') else ''))
                else:
                    blind = state in ('stalled', 'dark')
                    when = ''
                    if blind:
                        at, lasted = said.get('at'), said.get('forSeconds')
                        began = (at - lasted * 1000
                                 if isinstance(at, (int, float)) and isinstance(lasted, int)
                                 else None)
                        # An age only off two readings of a clock that was set,
                        # by the scanner's own rule for it rather than a copy
                        # of it here.
                        age = None if began is None else rig_age_ms(began, JR.now_ms())
                        if age is None:
                            when = ', since a time the clock cannot place'
                        else:
                            mins = age / 60000.0
                            when = (', for %d min' % round(mins) if mins < 90
                                    else ', for %.1f hours' % (mins / 60))
                    check('the camera can see', not blind,
                          'stalled — the same picture, byte for byte%s' % when
                          if state == 'stalled' else
                          'too dark to be sure of seeing a card arrive — the box '
                          'read %s of 255, which the gain does not count as a lit '
                          'screen%s' % (said.get('bright'), when)
                          if blind else
                          'nothing on record says it cannot',
                          'the camera is handing over one picture over and over. '
                          'The rig restarts it on its own, at most once in ten '
                          'minutes; if this stays or keeps coming back, power '
                          'down and reseat the camera\'s ribbon cable at both ends.'
                          if state == 'stalled' else
                          'a dim screen reads the same as an empty mount, so: '
                          'check the phone is in the mount with its screen on, '
                          'and turn its brightness up. If it is there and bright, '
                          'the box is drawn somewhere else — press ▣ Set box on '
                          'the driving screen and draw it again; if that is '
                          'right too, restart the scanner, which is what brought '
                          'the rig\'s own blind week to an end.')
            except Exception as e:                            # noqa: BLE001
                check('the camera can see', False,
                      'could not be asked (%s: %s)' % (type(e).__name__, e))

        # ...and whether a row can still be ADDED to it, which is a different
        # question and the one the rig actually depends on.
        #
        # Every line above asks whether the journal can be READ. On an SD card
        # remounted read-only — which scan_pi.py names outright as the classic
        # Pi failure — reading is perfect: every row comes back, nothing is
        # torn, and this printed "N rows readable, none torn" on a rig that
        # could not record another offer for the rest of the shift. sync.py
        # then read the same still-readable file, found nothing new, and
        # stamped the backup fresh, so the line above it reported a healthy
        # copy as well. Two greens and a silent, total loss of the only
        # permanent record.
        #
        # Opened for append and closed again, which writes no byte. This said
        # that asked the filesystem "the exact question the scanner will ask it
        # in a few seconds' time", and it does not: opening for append
        # allocates nothing, so on a FULL card it succeeds while the scanner's
        # next append fails at the write with ENOSPC. sync.py then finds no new
        # rows, stamps the backup and exits 0, and the line above says the
        # offers were backed up minutes ago — two greens over a total loss of
        # the record, the same shape as the read-only card. So the free space
        # is asked as well, below.
        #
        # It also said "it creates nothing that was not there", and `open(p,
        # 'a')` creates the file when it is absent — which is every first run
        # on a fresh rig, the run this script's own docstring recommends. So
        # the preflight left a 0-byte journal behind on a machine that had
        # none, under the sentence justifying it as safe to run against the one
        # file this project calls irreplaceable. Worse with sudo, which most of
        # the fix lines here start with: the journal is then created root-owned
        # in a user-owned directory and the scanner, running as the driver,
        # cannot append to it at all — the preflight causing the fault it is
        # here to find.
        #
        # So the absent case is asked of the DIRECTORY instead, which is the
        # same question the filesystem will answer for the first row: an
        # unwritable directory is exactly where the first append fails. The
        # file is created by whatever writes the first offer, as it always was.
        created = os.path.exists(journal_path)
        try:
            if created:
                with open(journal_path, 'a'):
                    pass
                writable, why = True, 'a row can be added'
            elif os.access(os.path.dirname(journal_path) or '.', os.W_OK):
                writable, why = True, ('no journal yet — the directory it will '
                                       'be written in accepts one')
            else:
                writable, why = False, ('no journal yet, and its directory '
                                        'cannot be written')
        except Exception as e:                                # noqa: BLE001
            writable, why = False, 'cannot be written (%s)' % e
        fix = ('the rig can read every offer it has already stored and cannot '
               'record another one. An SD card that has gone read-only is the '
               'usual cause, and it reads perfectly until you try to write: '
               'mount | grep " on / " will say ro. Nothing is being kept until '
               'this is fixed, and the backup will keep reporting success '
               'because the file it copies is unchanged.')
        # ...and whether there is ROOM for it, asked of the filesystem rather
        # than found out by writing. Not by appending a probe byte: this check
        # has already once created the file it was asking about, root-owned,
        # and caused the fault it exists to find (above). statvfs reads the
        # counters and changes nothing. `f_bavail`, not `f_bfree`, because the
        # scanner runs as the driver and the blocks kept back for root are not
        # its to use.
        #
        # The floor is four weeks at journal.WEEK_BYTES' measured 5.7MB a week,
        # 22.9MB. A week of room would clear the busiest measured day, 2.3MB,
        # two and a half times over, but the week is a floor on the rate — it
        # was measured by a replay that writes no seen, screen, promo, pair or
        # mark rows — and this script is run now and then rather than before
        # every shift, so what it warns about should still be weeks away when
        # it is read. The free figure is printed either way, so a card that is
        # merely filling can be watched filling.
        if writable:
            try:
                st = os.statvfs(os.path.dirname(journal_path) or '.')
                free = st.f_bavail * st.f_frsize
                weeks = free / float(JR.WEEK_BYTES)
                if free < FREE_WEEKS * JR.WEEK_BYTES:
                    writable = False
                    why = ('only %.1fMB free where it is kept — at most %.1f '
                           'weeks of driving, under the %d this asks for'
                           % (free / 1e6, weeks, FREE_WEEKS))
                    fix = ('the card is nearly full, and a full card still '
                           'opens the journal: the scanner only finds out at '
                           'the write, and from then on nothing is kept while '
                           'the backup keeps reporting success. df -h %s says '
                           'what is using it. Free space elsewhere — never by '
                           'deleting the journal or its .1/.2 rolls, which '
                           'are the record itself.'
                           % (os.path.dirname(journal_path) or '.'))
                else:
                    # "At most": WEEK_BYTES is the floor on the rate, so the
                    # real rig fills this room sooner than the figure says.
                    why += (' — %.0fMB free, at most about %.0f weeks of '
                            'driving' % (free / 1e6, weeks))
            except Exception as e:                            # noqa: BLE001
                # Not the read-only card: the journal has just opened for
                # append, so the one thing known is that the room is unknown.
                writable, why = False, 'free space could not be asked (%s)' % e
                fix = ('the journal opens, but how much room is left behind '
                       'it could not be asked, so a full card cannot be told '
                       'from one with room. df -h %s says it by hand.'
                       % (os.path.dirname(journal_path) or '.'))
        check('the journal can be written', writable, why, fix)
    except Exception as e:                                    # noqa: BLE001
        check('the journal file is whole', False, str(e))

    # The camera is the one thing that cannot be worked around.
    try:
        from picamera2 import Picamera2
        cameras = Picamera2.global_camera_info()
        if cameras:
            names = ', '.join(c.get('Model', '?') for c in cameras)
            check('camera detected', True, names)
            # The sensor's own modes, asked of the sensor. This line used to
            # print the IMX519's two sizes over a literal True whatever the
            # camera was, so on a Camera Module 3 the one line the doctor
            # printed about modes was the one line that could not be trusted.
            # The camera has to be opened to ask, and the service may be
            # holding it: then it is not checked, and says so.
            try:
                cam = Picamera2()
                try:
                    sizes = ['%dx%d' % tuple(m['size']) for m in cam.sensor_modes
                             if m.get('size')]
                finally:
                    cam.close()
                biggest = max((m[0] * m[1] for m in
                               (tuple(int(x) for x in sz.split('x')) for sz in sizes)),
                              default=0)
                check('full-frame modes available', biggest >= 2328 * 1748,
                      ' / '.join(sizes) or 'none reported',
                      'this sensor is smaller than the scanner is tuned for')
            except Exception as e:                            # noqa: BLE001
                check('full-frame modes available', True,
                      'not checked — the camera is in use (%s); stop the service '
                      'and run this again to see them' % str(e)[:60])
        else:
            check('camera detected', False, 'libcamera reports no cameras',
                  'check the ribbon cable, then add dtoverlay=imx519 to '
                  '/boot/firmware/config.txt and reboot')
    except ImportError as e:
        check('picamera2', False, str(e), 'sudo apt install -y python3-picamera2')
    except Exception as e:
        check('camera detected', False, str(e),
              'rpicam-hello --list-cameras   # see what libcamera thinks')

    # Focus deserves its own section, because the usual evidence is misleading:
    # rpicam-still lists --autofocus-mode whatever the camera is.
    try:
        import camera as CAM
        sensor, tunings = CAM.tuning_report()
        if not tunings:
            check('focus tuning', False, 'no tuning file found for %s' % sensor)
        else:
            # The verdict comes from the LOADER, not from the listing.
            #
            # tuning_report searches every ISP's directory on purpose, so that
            # an autofocus tuning sitting in the wrong one can be SHOWN — its
            # comment says so, and test_camera.py pins it. This line turned
            # that listing into the answer: `usable = [t for t in tunings if
            # t[1]]` over all of them. On a Pi 4 with an AF tuning under
            # .../rpi/pisp/ and none under .../rpi/vc4/ — the state camera.py's
            # own tuning_dirs() docstring records this machine having been in —
            # it printed "ok  autofocus available" and the report ended "All
            # good." about a lens libcamera will never move. The rig's own
            # answer for that machine is `supported: False`, which the
            # autopilot speaks as "no working autofocus" and the scan loop
            # prints as "focus not settable"; and the fix line below, the one
            # instruction that repairs it, was suppressed exactly when needed.
            #
            # camera.focus_answer is what start_camera itself asks, including
            # the UBERSCAN_TUNING override, so the preflight and the loop
            # cannot disagree about it any more.
            loadable, has_af = CAM.focus_answer(sensor)
            # ...and when the answer is no, whether an AF tuning exists that
            # this machine simply cannot load. That is a different diagnosis
            # from "no such file anywhere" and it has a different fix, so it is
            # said rather than folded into the count.
            stranded = [p for p, af in tunings if af and p != loadable]
            check('autofocus available', has_af,
                  loadable if has_af else
                  ('an autofocus tuning exists but not in the pipeline this '
                   'machine runs (%s) — libcamera will not load it, and '
                   'handing it over registers no cameras at all'
                   % stranded[0]) if stranded else
                  'none of %d tuning file(s) for %s contain an AF algorithm'
                  % (len(tunings), sensor),
                  'install Arducam\'s tuning for this module, then re-run. Point at '
                  'it directly with UBERSCAN_TUNING=/path/to/tuning.json if it lands '
                  'outside /usr/share/libcamera. Without it the lens cannot be moved '
                  'at all — focus it by hand using the sharpness number in preview.py')
            for path, af in tunings:
                print('      %s  %s%s' % ('AF  ' if af else 'no AF', path,
                                          '' if path == loadable
                                          else '   (not loaded here)'))
    except Exception as e:
        check('focus tuning', False, str(e))

    # Calibration is per-mount, so a missing config is expected on a fresh setup.
    config = os.path.join(HERE, 'config.json')
    check('calibration', os.path.exists(config),
          config if os.path.exists(config) else 'not calibrated yet',
          'python3 rpi/autopilot.py   # aims and calibrates on its own')

    # The parser is pure python and must pass regardless of any hardware.
    if has_cv2 and has_pytesseract:
        try:
            import calibrate as CAL
            import offer_parser as OP
            p = OP.parse('$7.09 6 items (6 units) 34 min (3.6 mi) total')
            # The seed a fresh config.json gets, rather than a rate typed in
            # here. This was a third hand-written copy of the same figure, in
            # the one file whose job is to tell you the rig is set up right.
            r = OP.rate(p, CAL.SEED_SETTINGS)
            good = p['pay'] == 7.09 and p['minutes'] == 34 and round(r['perHour'], 2) == 10.61
            check('parser self-test', good, '$7.09 / 34 min -> $%.2f/hr' % r['perHour'])
        except Exception as e:
            check('parser self-test', False, str(e))

    failed = [r for r in results if not r[1]]
    # Focus by hand still works, so a missing AF algorithm is not blocking.
    # Slower is not broken. A rig spawning a tesseract per read still reads
    # every card correctly, and one with no RAM disk still scans — both are
    # worth knowing and neither is a reason to refuse to start. Nor is a
    # count of fixes: a rig with no GPS reads every card.
    blocking = [r for r in failed
                if 'espeak' not in r[0] and 'calibration' not in r[0] and 'focus' not in r[0]
                and 'autofocus' not in r[0] and 'reading engine' not in r[0]
                and 'scratch space' not in r[0] and 'backed up' not in r[0]
                and 'can see' not in r[0] and 'usable fix' not in r[0]]

    print()
    # The next step is the autopilot, which aims, calibrates and scans on its
    # own — not the three scripts it replaced. And if the service is
    # installed it holds the camera, so it is stopped first.
    step = []
    if os.path.exists('/etc/systemd/system/uberscan.service'):
        step.append('  sudo systemctl stop uberscan   # it holds the camera while it runs')
    step.append('  python3 rpi/autopilot.py --speak   # aims, calibrates, then scans')
    if not failed:
        print('All good. Next:')
        print('\n'.join(step))
    elif not blocking:
        print('Nothing blocking. Finish setup with the fixes above, then:')
        print('\n'.join(step))
    else:
        print('%d blocking problem(s) — fix those first.' % len(blocking))
    return 1 if blocking else 0


if __name__ == '__main__':
    sys.exit(main())
