"""Tests for following the phone as it drifts.

    python3 rpi/test_track.py

Frames are synthesised — a bright rectangle on a dark ground, which is what the
detector actually keys on — so this runs anywhere OpenCV does.
"""

import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2

import track as T

ok = bad = 0

W, H = 1200, 900
PHONE = (300, 620)          # a portrait phone, comfortably inside the frame


def eq(name, got, want):
    global ok, bad
    good = got == want or (isinstance(want, float) and isinstance(got, (int, float))
                           and abs(got - want) < 0.51)
    if good:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


def frame_with_phone(x, y, size=PHONE):
    """A lit screen at (x, y), on a dark surround, with some texture on it."""
    frame = np.full((H, W, 3), 22, np.uint8)
    w, h = size
    cv2.rectangle(frame, (x, y), (x + w, y + h), (238, 240, 238), -1)
    # Card-ish content, so it is not a flat block. Placed as a fraction of the
    # phone rather than at fixed offsets, or a smaller phone gets its text
    # painted on the dark ground underneath it and stops being detectable at
    # all — which would make a shrunken-candidate test pass for the wrong
    # reason.
    for i in range(6):
        top = y + int(h * (0.52 + i * 0.072))
        cv2.rectangle(frame, (x + w // 15, top),
                      (x + w - w // 15, top + max(3, h // 40)), (90, 90, 90), -1)
    return frame


def quad_at(x, y, size=PHONE):
    w, h = size
    return np.float32([[x, y], [x + w, y], [x + w, y + h], [x, y + h]])


def settle(tracker, frame, checks, t0=0.0, step=2.0):
    """Run `checks` updates far enough apart to clear the recheck interval."""
    moved = 0
    for i in range(checks):
        if tracker.update(frame, now=t0 + step * (i + 1)):
            moved += 1
    return moved


# --- the detector has to find the synthetic phone at all --------------------
import pipeline as PL                                       # noqa: E402

found = PL.detect_screen_quad(frame_with_phone(400, 140), work_width=PL.DETECT_WIDTH)
ok_('detects the synthetic phone', found is not None)
# Detecting on a 640px thumbnail of a 1200px frame quantises the corners to
# about two capture pixels; on a 620px phone that is well under a percent.
ok_('detected corners land on it', T.distance(found, quad_at(400, 140)) < 5.0)

# The thumbnail path must agree with the full-resolution one, or every tracked
# quad would be quietly offset from the calibrated one.
full = PL.detect_screen_quad(frame_with_phone(400, 140))
ok_('thumbnail detection agrees with full', T.distance(found, full) < 4.0)

# --- a real move is not believed until it is repeated -----------------------
start = quad_at(400, 140)
SPAN = T.span(start)
MOVED = (460, 180)          # far enough to be a move rather than a nudge
ok_('the test move is a move, not a nudge',
    T.NUDGE * SPAN < T.distance(start, quad_at(*MOVED)) < T.MAX_JUMP * SPAN)

tr = T.QuadTracker(start)
drifted = frame_with_phone(*MOVED)
for i in range(T.AGREE - 1):
    eq('check %d does not move it' % (i + 1), tr.update(drifted, now=1.0 + 2.0 * i), False)
eq('the last one does', tr.update(drifted, now=1.0 + 2.0 * (T.AGREE - 1)), True)
ok_('and it moved toward the phone, not onto it',
    0 < T.distance(tr.quad, start) < T.distance(start, quad_at(*MOVED)))

# --- and it converges if the phone stays there ------------------------------
settle(tr, drifted, 8, t0=40.0)
ok_('converges on the new position', T.distance(tr.quad, quad_at(*MOVED)) < 4.0)
ok_('counted the moves', tr.moves >= 4)
eq('drift is not a re-lock', tr.jumps, 0)

# --- but a nudge is followed at once ----------------------------------------
# A candidate a hair from the corners and the same size as them is the screen;
# there is nothing else it could be, since anything else is excluded by one of
# those two tests. Waiting for five checks to agree before following it is four
# checks of the outline visibly lagging the phone for no gain.
nudged_at = (409, 147)
ok_('the test nudge is a nudge', T.distance(start, quad_at(*nudged_at)) < T.NUDGE * SPAN)
tr = T.QuadTracker(start)
eq('a nudge moves on the first check', tr.update(frame_with_phone(*nudged_at), now=1.0), True)
ok_('...toward it', 0 < T.distance(tr.quad, start))

# --- the recheck interval is honoured ---------------------------------------
# Frames arrive far faster than the corners are re-found, and adopting a move
# takes AGREE checks however many frames went past in the meantime.
tr = T.QuadTracker(start)
window = T.RECHECK_EVERY * (T.AGREE - 1) * 0.9      # just short of enough
for i in range(200):
    tr.update(drifted, now=10.0 + i * (window / 200.0))
eq('rapid frames cannot rush a move', tr.moves, 0)

# --- a nearby candidate of the wrong size is refused ------------------------
# The failure this stops is quiet and cumulative. Easing has no floor, so a
# candidate a fifth too small sits inside MAX_JUMP and could be followed a
# third of the way at a time, walking the outline down onto the white card or
# the lit half of a dimmed screen. Every step looks reasonable and the end
# state is a green box too small, with a crop measured against it.
tr = T.QuadTracker(start)
shrunk = (300 - 90, 620 - 190)         # same centre-ish, a third smaller
ok_('the shrunken candidate is nearby by the distance test',
    T.near(quad_at(445, 235, shrunk), start, T.MAX_JUMP))
ok_('...but not the same size', not T.same_size(quad_at(445, 235, shrunk), start))
settle(tr, frame_with_phone(445, 235, shrunk), 12)
eq('so the corners are left alone', tr.moves, 0)
ok_('and stay where they were', T.distance(tr.quad, start) < 0.01)
# And refused however hard it insists, for as long as being lured is the more
# likely story. That is no longer forever: a candidate the gate can never accept
# is also what a genuinely re-seated phone looks like, and refusing that one
# forever froze the corners with nothing reporting it. The stall watchdog draws
# the line at RECOVER_AFTER, which is well beyond this window — see the stuck
# tests further down.
eq('...and it is not adopted as a re-lock either', tr.jumps, 0)
ok_('...and this window is well inside the stall watchdog',
    12 * 2.0 < T.RECOVER_AFTER)
# Its evidence does not survive the refusal either. `agreeing` counts checks
# that saw the same thing; leaving it standing let a run of refused candidates
# walk the counter to the bar, so the first one that squeaked through moved the
# corners on sight with the authority of ten sightings of something else.
eq('and it banks no evidence on the way', tr.agreeing, 0)
settle(tr, frame_with_phone(*MOVED), 1, t0=500.0)
eq('so the next real candidate starts from scratch', tr.moves, 0)

# --- one bad frame cannot steal the corners ---------------------------------
tr = T.QuadTracker(start)
settle(tr, frame_with_phone(402, 142), T.AGREE + 1)
before = tr.quad.copy()
# A hand, a windscreen reflection: something bright and elsewhere, once.
tr.update(frame_with_phone(60, 400, size=(280, 300)), now=100.0)
eq('a single intruder moves nothing', T.distance(tr.quad, before), 0.0)
settle(tr, frame_with_phone(402, 142), T.AGREE + 1, t0=100.0)
ok_('and the real phone is still held', T.distance(tr.quad, quad_at(402, 142)) < 12.0)

# --- a screen that is simply gone leaves the calibration alone --------------
tr = T.QuadTracker(start)
dark = np.full((H, W, 3), 20, np.uint8)
settle(tr, dark, 5)
eq('a dark frame never moves the corners', T.distance(tr.quad, start), 0.0)
ok_('but it is reported as lost', tr.status()['lost'])
settle(tr, frame_with_phone(400, 140), T.AGREE + 1, t0=200.0)
eq('and recovers when the screen comes back', tr.status()['misses'], 0)

# --- a real knock is adopted outright, not eased ----------------------------
# The phone taken out and put back is the same event as the mount being
# knocked, and it is the one the driver actually notices. It used to need
# twice the agreement of any other move, which measured out at 93% of a 4.2s
# recovery - and nearer 10s on a Pi, where a read in flight stops the loop
# honouring the recheck interval at all. The shape gate makes that caution
# redundant, so it is the same bar as everything else.
tr = T.QuadTracker(start)
knocked = frame_with_phone(700, 220)
moved = settle(tr, knocked, T.AGREE + 2)
ok_('a sustained move is taken', moved >= 1)
ok_('and taken whole', T.distance(tr.quad, quad_at(700, 220)) < 5.0)
eq('recorded as a re-lock', tr.jumps, 1)
tr2 = T.QuadTracker(start)
settle(tr2, knocked, T.AGREE - 1)
eq('but not before it has insisted', T.distance(tr2.quad, start), 0.0)

# --- shape, which a diagonal cannot see -------------------------------------
# span() is the mean of the diagonals, and a diagonal is one number about a
# rectangle that needs two. This is the exact geometry a rig was photographed
# wearing: its outline on the Accept button and the dark strip beneath it,
# with a readable offer sitting above, untouched.
phone_q = np.float32([[100, 100], [795, 100], [795, 1612], [100, 1612]])   # 695x1512
strip_q = np.float32([[100, 100], [1440, 100], [1440, 330], [100, 330]])   # 1340x230
ok_('a flat strip passes for the right size', T.same_size(strip_q, phone_q))
ok_('...which is why size alone was never the guard', not T.same_shape(strip_q, phone_q))
dimmer = np.float32([[100, 100], [795, 100], [795, 1400], [100, 1400]])    # 695x1300
ok_('a dimmed screen is still the same shape', T.same_shape(dimmer, phone_q))
angled = np.float32([[100, 100], [760, 100], [760, 1550], [100, 1550]])    # 660x1450
ok_('and so is one seen from a slight angle', T.same_shape(angled, phone_q))

# --- the gate is anchored, so it cannot be walked downhill ------------------
# A relative test has no floor: every step is "the same size as the last", and
# the corners walk off the phone one reasonable step at a time. Worse, once
# they have, the real phone is *bigger* than the band allows the other way, so
# the thing being looked for is the one thing that can no longer be accepted.
tr = T.QuadTracker(start)
here = quad_at(400, 140)
ok_('the calibration is kept', T.distance(tr.calibrated, here) < 0.01)
w, h = PHONE
step = 0.0
for _ in range(6):
    w, h = int(w * 0.82), int(h * 0.82)
    settle(tr, frame_with_phone(400 + (PHONE[0] - w) // 2, 140 + (PHONE[1] - h) // 2,
                                (w, h)), 8, t0=step)
    step += 40.0
ok_('six shrinking candidates do not compound',
    T.span(tr.quad) / T.span(here) > T.SIZE_BAND[0] - 0.01)
# ...and the phone is still acceptable afterwards, which is the whole point.
ok_('the real screen is still recognised', tr.looks_like_the_screen(here))
settle(tr, frame_with_phone(400, 140), 12, t0=step + 40.0)
ok_('so it comes back', T.distance(tr.quad, here) < 20.0)

# --- the band has to answer the same question both ways round --------------
# A band is asked "is this candidate right for that screen" and later "is that
# screen right for this candidate". 1/0.78 is 1.2821, so a rounded 1.28 made
# those two disagree in a sliver — and a rig held in the sliver watched the
# phone sit plainly in frame for 1500 checks without moving.
lo, hi = T.SIZE_BAND
ok_('the band is self-inverse', abs(hi - 1.0 / lo) < 1e-9)
# Just inside the bound rather than exactly on it: float32 corners land a few
# parts in ten million either side of an exact ratio, so testing the knife
# edge tests the rounding rather than the rule.
centre = start.mean(axis=0)
edge = (centre + (start - centre) * (lo * 1.001)).astype(np.float32)
ok_('a quad at the bottom of the band is accepted', T.same_size(edge, start))
ok_('...and can still accept the screen back', T.same_size(start, edge))
# Stated directly: whatever ratio the band accepts, it must accept the inverse,
# or there is a sliver where A can adopt B and B can never adopt A back.
ok_('every accepted ratio has an accepted inverse',
    all(lo <= 1.0 / r <= hi for r in (lo, 1.0, hi, 0.9, 1.1)))
ok_('...which a rounded 1.28 would fail', not (lo <= 1.0 / lo <= 1.28))

# --- the calibration outlives the process ----------------------------------
# The tracked position is written back so the next run resumes where this one
# ended. If that same value were also the reference, every run would re-anchor
# to wherever the last one finished and the per-run bound would compound just
# as the per-check one used to: measured, two runs beside a phone-shaped decoy
# went 100% -> 79% -> 63%.
here = quad_at(400, 140)
tracked = here.copy()
for _ in range(3):
    tr = T.QuadTracker(tracked, calibrated=here)
    w, h = int(PHONE[0] * 0.8), int(PHONE[1] * 0.8)
    settle(tr, frame_with_phone(400 + (PHONE[0] - w) // 2, 140 + (PHONE[1] - h) // 2, (w, h)), 10)
    tracked = tr.quad.copy()
ok_('the bound holds across restarts, not just within a run',
    T.span(tracked) / T.span(here) > T.SIZE_BAND[0] - 0.01)
ok_('and the reference is the calibration, not the resume point',
    T.distance(T.QuadTracker(tracked, calibrated=here).calibrated, here) < 0.01)
eq('...defaulting to the starting quad when none is given',
   round(T.distance(T.QuadTracker(here).calibrated, here), 3), 0.0)

# --- and a stuck tracker is visible in the status --------------------------
# drift is measured against the last *save*, which mark_saved re-baselines, so
# corners far from the phone can report a contented zero. A rig did exactly
# that: "corners held, drift 0px from saved", every health line, while sitting
# 826px off.
tr = T.QuadTracker(start)
settle(tr, frame_with_phone(*MOVED), T.AGREE + 6)
tr.mark_saved(now=999.0)
eq('drift resets when the file catches up', round(tr.status()['drift']), 0)
ok_('wander does not', tr.status()['wander'] > 20)

# ...and never onto something that is not the same size of thing. A lit panel
# elsewhere in the car can be every bit as steady as the phone.
tr3 = T.QuadTracker(start)
settle(tr3, frame_with_phone(120, 120, size=(620, 700)), T.AGREE * 4)
eq('a differently sized bright thing never takes the lock', tr3.jumps, 0)
eq('...and leaves the corners alone', T.distance(tr3.quad, start), 0.0)
ok_('same_size accepts a phone seen slightly nearer',
    T.same_size(quad_at(400, 140, size=(330, 680)), start))
ok_('...and rejects something half the size',
    not T.same_size(quad_at(400, 140, size=(150, 310)), start))

# --- saving is rate limited and drift limited -------------------------------
tr = T.QuadTracker(start)
eq('nothing to save at rest', tr.needs_save(now=1000.0), False)
tr.quad = quad_at(403, 143)
eq('a nudge is not worth a write', tr.needs_save(now=1000.0), False)
tr.quad = quad_at(430, 170)
eq('a real drift is', tr.needs_save(now=1000.0), True)
tr.mark_saved(now=1000.0)
eq('saving clears it', tr.needs_save(now=1001.0), False)
tr.quad = quad_at(480, 220)
eq('and it will not write again immediately', tr.needs_save(now=1010.0), False)
eq('but will once the interval passes', tr.needs_save(now=1040.0), True)

# --- following on a small stream, reporting in capture coordinates ----------
# This is how the scanner really runs it: corners are found on the 640-wide
# preview the motion gate already has, and have to land on the sensor frame.
SCALE = (3.6375, 3.6417)          # 2328x1748 capture against a 640x480 stream


def small(x, y, size=(150, 330)):
    """The same scene as frame_with_phone, at preview scale."""
    f = np.full((480, 640, 3), 22, np.uint8)
    w, h = size
    cv2.rectangle(f, (x, y), (x + w, y + h), (238, 240, 238), -1)
    for i in range(6):
        cv2.rectangle(f, (x + 8, y + 170 + i * 24), (x + w - 8, y + 179 + i * 24), (90, 90, 90), -1)
    return f


def big_quad(x, y, size=(150, 330)):
    w, h = size
    return np.float32([[x, y], [x + w, y], [x + w, y + h], [x, y + h]]) * np.float32(SCALE)


start_small = big_quad(240, 70)
tr = T.QuadTracker(start_small, scale=SCALE)
eq('a preview-scale tracker starts where told', T.distance(tr.quad, start_small), 0.0)
settle(tr, small(240, 70), T.AGREE + 1)
ok_('and holds a still phone', T.distance(tr.quad, start_small) < 12.0)

# A 6px slide in the preview is a 22px slide on the sensor — which is the whole
# reason for tracking, and it must be reported at sensor scale.
tr = T.QuadTracker(start_small, scale=SCALE)
settle(tr, small(246, 74), 14)
moved = T.distance(tr.quad, start_small)
ok_('a small-stream nudge is scaled up', moved > 15.0)
ok_('...and lands on the phone, not past it', T.distance(tr.quad, big_quad(246, 74)) < 14.0)

# A single number must behave exactly like a matching pair.
tr_one = T.QuadTracker(big_quad(240, 70), scale=3.6375)
eq('a scalar scale is accepted', [round(v, 4) for v in tr_one.scale.tolist()], [3.6375, 3.6375])

# --- being stuck is not the same as being lost ------------------------------
# Judging every candidate against the calibration is what stops the corners
# walking downhill, and it has no upper bound by design. The cost is that a
# screen the calibration does not recognise can never be adopted, however
# plainly it is there: re-seat the phone a quarter further back and the size
# test refuses the real screen on every check, forever. The corners freeze, and
# because a candidate *was* found each time, `misses` stays at zero and the
# health line goes on reporting them held.
SMALLER = (210, 434)                       # the same phone, 0.7x — outside SIZE_BAND
CAL = quad_at(400, 140)
reseated = frame_with_phone(430, 200, size=SMALLER)

tr = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
ok_('a re-seated phone is refused by the gate',
    not tr.looks_like_the_screen(quad_at(430, 200, size=SMALLER)))

settle(tr, reseated, 2, step=1.0)
eq('...and the corners do not move for it', tr.rebaselines, 0)
ok_('...and it is not called stuck straight away, because that is also what an '
    'ordinary move looks like while it gathers agreement',
    not tr.status()['stalled'])

settle(tr, reseated, 6, t0=2.0, step=T.STALL_VISIBLE / 2.0)
ok_('...but it is reported as stuck once it outlasts a re-lock',
    tr.status()['stalled'])
ok_('...and not as lost, because the screen is right there',
    not tr.status()['lost'])
eq('...and still nothing has moved', tr.rebaselines, 0)

settle(tr, reseated, 12, t0=20.0, step=T.RECOVER_AFTER / 4.0)
eq('after RECOVER_AFTER the corners are un-stuck', tr.rebaselines, 1)
ok_('...and land on the screen that is actually there',
    T.distance(tr.quad, quad_at(430, 200, size=SMALLER)) < 12.0)
ok_('...and stop reporting stuck', not tr.status()['stalled'])
# This is the check that says the second reference is needed at all: routing
# `same_size` back at the immutable calibration is the one change that fails it,
# and it is the whole of the trap the re-baseline's own comment defends —
# "unsticking the corners once and then refusing every correction to them
# afterwards". Measured on a patched copy: 121 passed, 1 FAILED, this one.
ok_('...with the SIZE the gate judges against taken as out of date, '
    'so corrections still work',
    tr.looks_like_the_screen(quad_at(432, 202, size=SMALLER)))
# ...and the calibration itself is NOT out of date, which is the half that was
# being thrown away with it. Two things want the screen as the driver
# calibrated it: `wander`, and the shape test.
ok_('...while the calibration itself is untouched',
    T.distance(tr.calibrated, CAL) < 0.01)
# The one number on the health line built to survive a save was being blinded
# by the event it exists to survive: `wander` went to 0.0 the moment the
# watchdog fired, on the reading that had something to report.
ok_('...so wander still reports the distance from it (%.1f)'
    % tr.status()['wander'], tr.status()['wander'] > 20.0)

# --- ...and the adopted size outlives a restart ------------------------------
# `adopted` began as a copy of the calibration on every construction, so the
# next start judged the re-seated phone against the old size again: the first
# bump of the shift past a nudge left the corners on the old rectangle until
# RECOVER_AFTER ran out once more. Every boot, every autoupdate, every crash.
# Driven the way scan_pi.py does it: the record written beside trackedQuad,
# read back through JSON, handed to the next tracker as `adopted=`.
import json                                                  # noqa: E402

_kept, _kept_for = (json.loads(json.dumps(v)) for v in tr.adopted_record())
_resumed = T.adopted_to_resume(_kept, _kept_for, json.loads(json.dumps(CAL.tolist())))
ok_('the adopted size is resumed against the calibration it was adopted for',
    _resumed is not None and np.allclose(_resumed, tr.adopted))
_bumped = quad_at(450, 215, size=SMALLER)    # the re-seated phone, nudged 25px
_cold = T.QuadTracker(tr.quad.copy(), calibrated=CAL.copy())
_warm = T.QuadTracker(tr.quad.copy(), calibrated=CAL.copy(), adopted=_resumed)
ok_('...the premise: without it, a restart refuses the re-seated phone again',
    not _cold.looks_like_the_screen(_bumped))
ok_('...and with it, the restart follows a nudge of it at once',
    _warm.looks_like_the_screen(_bumped))
# Followed, not just judged: the same bump, the same few checks, both trackers.
settle(_cold, frame_with_phone(450, 215, size=SMALLER), 8, t0=100.0, step=1.0)
settle(_warm, frame_with_phone(450, 215, size=SMALLER), 8, t0=100.0, step=1.0)
ok_('...so the corners reach the bumped phone within a few checks (%.1fpx off; '
    '%.1fpx without it)' % (T.distance(_warm.quad, _bumped), T.distance(_cold.quad, _bumped)),
    T.distance(_warm.quad, _bumped) < T.distance(_cold.quad, _bumped) / 2.0)
ok_('...while the calibration is still what shape and wander are judged against',
    T.distance(_warm.calibrated, CAL) < 0.01 and _warm.status()['wander'] > 20.0)
# A recalibration or a Set box writes a new `quad`, and a size adopted against
# the old one says nothing about the new screen; nothing else clears the key.
ok_('...but not once the calibration has changed under it',
    T.adopted_to_resume(_kept, _kept_for, quad_at(380, 120).tolist()) is None)
ok_('...nor with either half missing',
    T.adopted_to_resume(_kept, None, CAL.tolist()) is None
    and T.adopted_to_resume(None, _kept_for, CAL.tolist()) is None)
ok_('...nor from a value that is not four corners',
    T.adopted_to_resume([[1, 2], [3, 4]], _kept_for, CAL.tolist()) is None
    and T.adopted_to_resume([[float('nan'), 0]] * 4, _kept_for, CAL.tolist()) is None
    and T.adopted_to_resume('box', _kept_for, CAL.tolist()) is None)
ok_('...and with nothing passed, size starts from the calibration as before',
    np.allclose(T.QuadTracker(CAL.copy()).adopted, CAL))

# ...and an intermittent detector cannot hide any of that.
#
# The miss branch cleared the stall clocks on EVERY blank check, so one check
# finding nothing inside the five-second window silenced the report and one
# inside the thirty-second window cancelled the un-sticking. The comment in
# that branch already said this must not happen and the guard under it was
# unreachable — `_forget_stall()` two lines up had already nulled the clock it
# tests. Deleting that guard's body outright left all 138 checks passing, which
# is what an unreachable branch looks like.
#
# A blank check is the ordinary case, not a contrived one: a hand reaching to
# tap Accept, a frame caught mid-redraw, a screen washed out in daylight — and
# that last one is the very state the "outline stuck" message blames.
_blank = frame_with_phone(430, 200, size=(4, 4))    # too small for the detector


def _stuck_by(blank_every, seconds=90.0, step=0.5):
    """When a frozen outline is reported, with one blank check every so often."""
    t = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
    now = 0.0
    while now < seconds:
        now += step
        blank = blank_every and (now % blank_every) < step
        t.update(_blank if blank else reseated, now=now)
        if t.status()['stalled']:
            return now
    return None


# The control: with nothing blanking it, this is the existing behaviour.
eq('a frozen outline is reported after STALL_VISIBLE', _stuck_by(None), 5.5)
# Was NEVER for both of these — four minutes of scanning through a crop that is
# not the card, with `stalled` false, `lost` false and `wander` 0.0 the whole
# time, so the health line read "corners held, 0px from calibration".
eq('...and one blank check every five seconds does not hide it',
   _stuck_by(5.0), 5.5)
eq('...nor one every two', _stuck_by(2.0), 5.5)

# The other half of the same rule, and the reason the guard is a guard: a
# screen that really has gone DOES clear the clocks, because then there is
# nothing for the corners to be off. LOST_AFTER consecutive misses is this
# project's existing answer to "really gone".
_gone = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
settle(_gone, reseated, 6, step=T.STALL_VISIBLE / 2.0)
ok_('a frozen outline is reported while the screen is there',
    _gone.status()['stalled'])
for _i in range(T.LOST_AFTER + 1):
    _gone.update(_blank, now=40.0 + _i)
ok_('...and stops being reported once the screen is genuinely gone',
    not _gone.status()['stalled'])
ok_('...which is said as lost instead', _gone.status()['lost'])
# The scan loop asks `lost` and `stalled` on every frame as properties, without
# building status(); the two must be one answer, both ways round.
_both = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
_seen = []
settle(_both, reseated, 6, step=T.STALL_VISIBLE / 2.0)
_seen.append((_both.lost, _both.stalled, _both.status()['lost'], _both.status()['stalled']))
for _i in range(T.LOST_AFTER + 1):
    _both.update(_blank, now=40.0 + _i)
_seen.append((_both.lost, _both.stalled, _both.status()['lost'], _both.status()['stalled']))
eq('the loop\'s per-frame lost and stalled are status()\'s, stuck and then gone',
   _seen, [(False, True, False, True), (True, False, True, False)])

# It must not fire in place of the ordinary path, which is far quicker.
tr = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
settle(tr, frame_with_phone(430, 200), 14, step=0.5)
eq('a phone that merely moved is re-locked, not un-stuck', tr.rebaselines, 0)
ok_('...and the corners followed it well inside the stall window',
    T.distance(tr.quad, quad_at(430, 200)) < 12.0)

# The thing that must NOT come back: a run of steadily shrinking detections is
# a walk downhill, not a screen sitting still, and the anchor resets under it so
# the clock never runs.
tr = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
for i in range(20):
    scale = 0.85 ** (i + 1)
    size = (max(40, int(300 * scale)), max(80, int(620 * scale)))
    tr.update(frame_with_phone(400, 140, size=size), now=100.0 + i * 2.0)
eq('a downhill walk is never adopted', tr.rebaselines, 0)
ok_('...and the corners are still the calibrated size',
    T.same_size(tr.quad, CAL))

# ...and the same walk in the SHAPE dimension, which was still open.
#
# The size gate has to forgive a re-seated phone, so its reference moves. Shape
# does not: a phone re-seated is the same rectangle, and nothing about a mount
# turns a 2.07 screen into a 1.2 one. Both used to be anchored to the field the
# recovery paths move, so a candidate that was squatter as well as smaller
# dragged the outline's proportions with it, one patient step at a time — and a
# box that short feeds a crop that is a fraction of the card.
#
# Two steps is enough to leave ASPECT_BAND. Each one is still, phone-shaped
# enough to pass on its own, and held past RECOVER_AFTER so the watchdog adopts
# it — which is exactly the patient decoy this file already knows about, in the
# one dimension nothing was holding.
# T.aspect, not a second copy of it: same_shape is what this is about and it is
# the ratio same_shape computes that has to stay inside the band.
tr = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
t = 0.0
for step in (1, 2):
    # 0.72x the size and 1.30x squatter each time.
    size = (int(300 * 0.72 ** step * 1.30 ** step), int(620 * 0.72 ** step))
    settle(tr, frame_with_phone(400, 140, size=size), 12,
           t0=t, step=T.RECOVER_AFTER / 4.0)
    t += 12 * (T.RECOVER_AFTER / 4.0) + 1.0
eq('a walk that gets squatter as well as smaller is adopted once, not twice',
   tr.rebaselines, 1)
ok_('...so the outline keeps the calibrated proportions (%.2f of them)'
    % (T.aspect(tr.quad) / T.aspect(CAL)),
    T.aspect(tr.quad) / T.aspect(CAL) > T.ASPECT_BAND[0])

# ...and neither is a strip. Only the size test is given up when un-sticking;
# the shape test is what tells a screen from the Accept bar beneath it, and it
# still applies however long the strip sits there.
strip = np.full((H, W, 3), 22, np.uint8)
cv2.rectangle(strip, (200, 700), (1000, 790), (238, 240, 238), -1)
tr = T.QuadTracker(CAL.copy(), calibrated=CAL.copy())
settle(tr, strip, 30, step=2.0)
eq('a steady strip is never adopted, however long it sits there', tr.rebaselines, 0)
eq('...and never moves the corners at all', tr.moves, 0)

# --- the card is presented in the middle, so the middle is the anchor -------
# Stored position goes stale when the mount is nudged and stored size goes stale
# when the phone is re-seated. Where the driver aims the card does not: a screen
# holding the centre while the corners are elsewhere is the phone, and the
# corners are on something else. Size deliberately does not have to match, since
# a size the calibration refuses is exactly what leaves the corners stuck.
OFF_TO_ONE_SIDE = quad_at(60, 120)
tr = T.QuadTracker(OFF_TO_ONE_SIDE.copy(), calibrated=OFF_TO_ONE_SIDE.copy())
centred = frame_with_phone(450, 140)          # the frame centre falls inside it
moved_at = None
for i in range(12):
    if tr.update(centred, now=1.0 + i * 0.5) and moved_at is None:
        moved_at = i * 0.5
ok_('corners off to one side move onto the centred card', tr.centred >= 1)
ok_('...quickly, not after the stall timeout',
    moved_at is not None and moved_at < T.RECOVER_AFTER / 2.0)
ok_('...and land on it', T.distance(tr.quad, quad_at(450, 140)) < 15.0)

# Already on it: nothing to correct, and nothing should move.
tr = T.QuadTracker(quad_at(450, 140), calibrated=quad_at(450, 140))
settle(tr, centred, 20, step=0.5)
eq('a card already held is left alone', tr.centred, 0)

# The decoy this must never adopt. A strip across the middle of the frame holds
# the centre perfectly well; shape is what refuses it, and shape still applies.
strip = np.full((H, W, 3), 22, np.uint8)
cv2.rectangle(strip, (200, 400), (1000, 500), (238, 240, 238), -1)
tr = T.QuadTracker(start, calibrated=start)
settle(tr, strip, 40, step=0.5)
eq('a strip across the centre is never adopted', tr.centred, 0)
eq('...and moves nothing at all', tr.moves, 0)

# --- the outline must never freeze silently ---------------------------------
# A detector does not give the same answer twice. In bright light the threshold
# that loses the sky is very nearly the one that loses the grey map panel too,
# so consecutive checks can alternate between the whole screen and just the
# white offer card on it. Those are not two opinions about where the screen is —
# the second is not an opinion about the screen at all — and treating it as one
# reset the recovery anchor on every other check. The clock never got past a
# single interval: 100 seconds with moves 0, jumps 0, and `stalled` never true,
# so nothing was reported either.
def card_panel_only(x, y, size=PHONE):
    """A screen where only the white offer card is bright enough to find."""
    frame = np.full((H, W, 3), 22, np.uint8)
    w, h = size
    cv2.rectangle(frame, (x, y + h // 2), (x + w, y + h), (250, 250, 250), -1)
    cv2.rectangle(frame, (x + 8, y + h // 2 + 14), (x + w - 8, y + h // 2 + 30),
                  (40, 40, 40), -1)
    return frame


# A mount knocked *closer*, so the screen is bigger than the calibration knows
# and the size gate refuses it every time — which is the state the watchdog
# exists for. Bigger rather than smaller so the card panel on its own still
# clears the detector's own area floor; a panel below that floor is not found at
# all, which is a different failure with a different name (`lost`).
RESEATED = (300, 30)
RESEATED_SIZE = (int(PHONE[0] * 1.35), int(PHONE[1] * 1.35))
ok_('the re-seated screen is a size the gate refuses',
    not T.same_size(quad_at(*RESEATED, size=RESEATED_SIZE), start))
tr = T.QuadTracker(start.copy(), calibrated=start.copy())
panel = card_panel_only(*RESEATED, size=RESEATED_SIZE)
whole = frame_with_phone(*RESEATED, size=RESEATED_SIZE)
ok_('...and both the screen and its card panel are found at all',
    PL.detect_screen_quad(whole, work_width=PL.DETECT_WIDTH) is not None
    and PL.detect_screen_quad(panel, work_width=PL.DETECT_WIDTH) is not None)
t = 0.0
for i in range(200):
    t += 0.5
    tr.update(whole if i % 2 else panel, now=t)
ok_('a wobbling detector still lets the corners recover', tr.rebaselines >= 1)
ok_('...onto the screen',
    T.distance(tr.quad, quad_at(*RESEATED, size=RESEATED_SIZE)) < 60.0)

# ...and when nothing adoptable is ever offered, it must at least *say* so.
# Adopting the card panel is not the answer: the crop is a fraction of the
# corners, so corners drawn round the card read the journey and lose the payout.
tr = T.QuadTracker(start.copy(), calibrated=start.copy())
t = 0.0
for _ in range(60):
    t += 0.5
    tr.update(panel, now=t)
eq('a card panel is never adopted as the screen', tr.moves, 0)
ok_('...but being stuck on it is reported', tr.status()['stalled'])
ok_('...and not as being lost, which it is not', not tr.status()['lost'])

# The report must not fire on an ordinary re-lock, which looks the same for the
# couple of seconds it spends gathering agreement.
tr = T.QuadTracker(start.copy(), calibrated=start.copy())
settle(tr, frame_with_phone(*MOVED), T.AGREE, step=0.5)
ok_('a routine re-lock is not called stuck', not tr.status()['stalled'])

# --- saying when the outline is visibly on the wrong thing -------------------
# The caller's question is "should I read right now?", and while a re-lock is
# being argued the answer is no. A read is several hundred milliseconds of the
# loop that would fix the corners, so reading a rectangle already known to be
# wrong does not merely waste the read — it postpones the correction. A rig
# reached one verdict from eight reads, seven of them of the old rectangle.
tr = T.QuadTracker(start.copy(), calibrated=start.copy())
ok_('nothing is disputed before anything has been seen', not tr.disputing(0.0))
tr.update(frame_with_phone(400, 140), now=1.0)
ok_('...nor when the phone is where the corners are', not tr.disputing(1.0))

far = (400 + int(T.MAX_JUMP * SPAN) + 60, 140)
tr = T.QuadTracker(start.copy(), calibrated=start.copy())
tr.update(frame_with_phone(*far), now=1.0)
ok_('a screen well away from the corners is a dispute', tr.disputing(1.0))
ok_('...and it does not last forever', not tr.disputing(1.0 + T.DISPUTE_PATIENCE))

# An empty mount is not a dispute — there is nothing to argue with.
tr.update(np.full((H, W, 3), 22, np.uint8), now=2.0)
ok_('no screen at all is not a dispute', not tr.disputing(2.0))

# Nor is a candidate the shape gate refuses. Holding reads on one of those would
# stall the scanner every time something bright crossed the frame, which is the
# whole reason the gate exists.
tr = T.QuadTracker(start.copy(), calibrated=start.copy())
tr.update(frame_with_phone(far[0], far[1], size=(PHONE[0] // 3, PHONE[1] // 3)), now=1.0)
ok_('a candidate the gate refuses is not a dispute', not tr.disputing(1.0))

# And once the corners are on it, the argument is over.
tr = T.QuadTracker(start.copy(), calibrated=start.copy())
settle(tr, frame_with_phone(*far), 10, step=0.5)
ok_('the corners followed the phone', T.distance(tr.quad, quad_at(*far)) < 30.0)
ok_('...and nothing is disputed any more', not tr.disputing(5.0))

# --- the centre path does not need five checks -------------------------------
# It fires on three independent conditions at once — the candidate holds the
# middle of the frame, the corners do not, and the shape still matches the
# calibration — and it cannot oscillate, because the move puts the corners on
# the centre and the second condition then refuses to fire again. Five checks on
# top of that is evidence bought twice, and the wait is most of what a driver
# feels as "slow".
ok_('the centre bar is lower than the general one', T.CENTRE_AGREE < T.AGREE)

middle = ((W - PHONE[0]) // 2, (H - PHONE[1]) // 2)
corner = quad_at(20, 20)
tr = T.QuadTracker(corner.copy(), calibrated=corner.copy())
centred = frame_with_phone(*middle)
checks = 0
while checks < 10:
    checks += 1
    if tr.update(centred, now=0.5 * checks):
        break
eq('a phone in the middle is taken after CENTRE_AGREE checks', checks, T.CENTRE_AGREE)
eq('...and it is recorded as the centre rule', tr.centred, 1)
ok_('...landing on the phone', T.distance(tr.quad, quad_at(*middle)) < 30.0)
# Self-limiting: the corners now hold the centre, so the rule has nothing left
# to correct and cannot keep firing.
before = tr.centred
settle(tr, centred, 6, t0=100.0, step=0.5)
eq('...and then stops firing, because the corners hold the centre now',
   tr.centred, before)

# The lower bar must not become a way for a general re-lock to sneak through on
# two checks: a phone that does *not* hold the centre still argues its case in
# full.
off = quad_at(20, 20)
tr = T.QuadTracker(off.copy(), calibrated=off.copy())
away = (W - PHONE[0] - 20, H - PHONE[1] - 20)
moves = 0
for i in range(T.CENTRE_AGREE):
    if tr.update(frame_with_phone(*away), now=0.5 * (i + 1)):
        moves += 1
eq('a phone nowhere near the middle still needs the full agreement', moves, 0)

# --- geometry ---------------------------------------------------------------
eq('distance of a quad to itself', T.distance(start, start), 0.0)
eq('shifting by 10px reads as 10px', round(T.distance(start, quad_at(410, 140))), 10.0)
ok_('near() scales with the screen', T.near(quad_at(400, 160), start, 0.10))
ok_('...and rejects a real jump', not T.near(quad_at(400, 400), start, 0.10))
half = T.ease_toward(start, quad_at(500, 140), 0.5)
eq('easing halfway lands halfway', round(T.distance(half, quad_at(450, 140))), 0.0)

# --- the centre recovery, which had never once fired -------------------------
#
# "A screen that holds the centre, while the corners do not, is not a candidate
# to be weighed against a stored size — it is the phone." The branch that says
# so was reading `agreeing`, and the size gate twelve lines below it sets
# `agreeing = 0` on every refusal. The centre rule exists FOR candidates the
# size gate refuses, so it was gated on a counter that its own precondition had
# just cleared: it could never reach two.
#
# Measured before the fix, over 40 checks of a phone re-seated to 0.72x sitting
# on the frame centre with the corners parked aside: `centred` stayed 0. The rig
# did get out of that state, but by the 30-second re-baseline — half a minute of
# reading through corners that are on the wrong thing, which is most of an
# offer's life.
_CW, _CH = 1200, 900
_MID = (_CW // 2, _CH // 2)
_CAL = np.array([[100, 100], [500, 100], [500, 700], [100, 700]],
                dtype=np.float32)                      # 400x600, a 2:3 screen


def _lit(w, h, cx=None, cy=None):
    """A dark cabin with one lit, text-bearing rectangle in it."""
    cx = _MID[0] if cx is None else cx
    cy = _MID[1] if cy is None else cy
    f = np.full((_CH, _CW), 18, np.uint8)
    x0, y0 = cx - w // 2, cy - h // 2
    cv2.rectangle(f, (x0, y0), (x0 + w, y0 + h), 235, -1)
    for yy in range(y0 + 12, y0 + h - 12, 26):
        cv2.rectangle(f, (x0 + 14, yy), (x0 + w - 14, yy + 9), 24, -1)
    return f


def _watch(frame, checks=20):
    """Show the tracker one scene for a while; return it."""
    tr = T.QuadTracker(_CAL, scale=(1, 1), calibrated=_CAL)
    at = 1000.0
    for _ in range(checks):
        at += 0.4
        tr.update(frame, now=at)
    return tr


_reseated = _lit(int(400 * 0.72), int(600 * 0.72))
_got = _watch(_reseated)
ok_('a phone re-seated smaller, on the centre, is adopted at all (%d)'
    % _got.centred, _got.centred >= 1)
# Quickly, which is the whole value of it: the re-baseline already got there
# eventually, so a recovery that took as long would be worth nothing.
_quick = T.QuadTracker(_CAL, scale=(1, 1), calibrated=_CAL)
_at, _fired = 1000.0, None
for _i in range(1, 21):
    _at += 0.4
    _quick.update(_reseated, now=_at)
    if _quick.centred and _fired is None:
        _fired = _i
ok_('...within a few checks rather than the 30-second re-baseline (check %s)'
    % _fired, _fired is not None and _fired <= 5)
ok_('...and the size reference moves with it, or the next check refuses it again',
    np.allclose(_got.adopted, _got.quad))

# The guards that keep it from being a way for the corners to wander. Both are
# demonstrated rather than asserted from the comment, because this branch spent
# its whole life unreachable and nothing had ever exercised what it refuses.
#
# Shape first: same_shape against the CALIBRATION is inside _holds_the_centre,
# so a bright thing of the wrong shape is refused before it is ever counted.
eq('a wide bright thing on the centre is not the phone',
   _watch(_lit(520, 240)).centred, 0)
eq('...nor a tall narrow one', _watch(_lit(150, 560)).centred, 0)
# ...and the corners already being on the phone is not something to correct.
eq('a phone the corners are already on is left alone',
   _watch(_lit(400, 600, cx=300, cy=400)).centred, 0)
# A frame with no screen in it must not count toward the rule either.
eq('an empty mount adopts nothing',
   _watch(np.full((_CH, _CW), 18, np.uint8)).centred, 0)

# --- the wall clock stepping back --------------------------------------------
# Everything the tracker times is an interval, so its own clock is the
# monotonic one. It was the wall clock, which NTP steps: an hour back, and the
# recheck (`now - _last_check < recheck`) stopped for the hour, while a dispute
# open across the step stayed open for the hour too — and the loop puts off
# every read it wants while one is open. Driven here the way the loop drives
# it, without a `now`, on a clock whose wall half steps and whose monotonic
# half does not, as on a Pi that NTP has just corrected.
class _SteppedClock(object):
    """time.time() and time.monotonic(), moved by hand; the wall one steps."""

    def __init__(self):
        self.mono = 5000.0
        self.step = 0.0

    def monotonic(self):
        return self.mono

    def time(self):
        return 1_790_000_000.0 + self.mono + self.step


_clock = _SteppedClock()
_real_clock, _real_detect = T.time, T.PL.detect_screen_quad
_detects = [0]


def _counted(*a, **k):
    _detects[0] += 1
    return _real_detect(*a, **k)


T.time, T.PL.detect_screen_quad = _clock, _counted
try:
    _st = T.QuadTracker(start.copy(), calibrated=start.copy())
    _home = frame_with_phone(400, 140)
    for _i in range(10):
        _clock.mono += 0.1
        _st.update(_home)
    _before = _detects[0]
    _clock.step = -3600.0
    for _i in range(100):                 # the next 10 s, a frame every 0.1 s
        _clock.mono += 0.1
        _st.update(_home)
    _after = _detects[0] - _before
    ok_('the tracker goes on rechecking after the wall clock steps back an hour '
        '(%d rechecks in the next 10 s, one every %.1f s due)' % (_after, T.RECHECK_EVERY),
        _after >= int(10.0 / T.RECHECK_EVERY) - 1)

    # A dispute open when the clock steps: the phone well away from the corners.
    _clock.step = 0.0
    _st = T.QuadTracker(start.copy(), calibrated=start.copy())
    _st.update(frame_with_phone(*far))
    ok_('the premise: a screen well away from the corners opens a dispute', _st.disputing())
    _clock.step = -3600.0
    _clock.mono += T.DISPUTE_PATIENCE + 0.1
    ok_('...and a dispute open across a step back ends after its patience, not an '
        'hour later', not _st.disputing())
    _clock.step = 0.0
    _st = T.QuadTracker(start.copy(), calibrated=start.copy())
    _st.update(frame_with_phone(*far))
    _clock.step = 3600.0
    _clock.mono += 0.1
    ok_('...nor is one cut short by a step forward', _st.disputing())
finally:
    T.time, T.PL.detect_screen_quad = _real_clock, _real_detect

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d tracker checks passed' % ok)
sys.exit(1 if bad else 0)
