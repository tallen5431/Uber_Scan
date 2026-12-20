#!/usr/bin/env python3
"""One command that takes the rig from nothing to scanning.

    python3 rpi/autopilot.py            # the whole thing
    python3 rpi/autopilot.py --json     # same, machine-readable (server.js uses this)

There were four steps to run in order, each of which had to be stopped before
the next could have the camera. That is a sequence to memorise and a camera to
fight over, so it is done here instead:

  check   — dependencies, camera, focus
  aim     — serves the live preview and waits for the mount to be good
  calibrate — the moment the frame holds steady and sharp, locks in the corners
  scan    — reads offers, for as long as it runs

Already calibrated, it goes straight to scanning. Delete rpi/config.json (or
pass --recalibrate) to set the mount up again.
"""

import argparse
import json
import os
import sys
import threading
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import handoff as HO                                          # noqa: E402

# A `kill -USR2` (the profile request, rpi/profile_threads.py) that reaches
# this process — during calibration, before it hands over to scan_pi.py — must
# not end it, which is SIGUSR2's default. Ignored, not handled: an ignore
# survives the execv below and covers the moment before scan_pi.py's own first
# lines catch it (_EARLY_PROFILE there), where a handler would not.
import signal as _signal                                      # noqa: E402
try:
    _signal.signal(_signal.SIGUSR2, _signal.SIG_IGN)
except (AttributeError, ValueError, OSError):
    pass

# Same reason as the copy in camera.py, set here too because check() imports
# picamera2 before anything imports camera, and this has to be in the
# environment before libcamera starts talking.
os.environ.setdefault('LIBCAMERA_LOG_LEVELS', '*:WARN')

HERE = os.path.dirname(os.path.abspath(__file__))
CONFIG = os.path.join(HERE, 'config.json')

# The same file the scanner will write once this hands over, rather than a
# second one beside it. scan_pi picks RAM over the card — the live view is
# ~50kB a frame several times a second and none of it survives a reboot — and
# this phase was writing to the card regardless, so the web side had two
# candidates to choose between by mtime when it should only ever have had one.
# Imported rather than repeated, because a copy of that rule is a copy that
# goes out of step. handoff.py and not scan_pi.py: check() below exists to find
# out whether the OCR stack is installed, and `import scan_pi` at the top of
# this file would import cv2 to answer that.
SNAPSHOT = HO.frame()

# The frame has to be this good, this consistently, before calibrating itself.
# One lucky frame while the bracket is still in your hand is not a mount.
STABLE_READINGS = 6
STABLE_INTERVAL = 0.5

# How many frames calibrate_from may look through for one worth writing down.
# Six at the aiming interval is three seconds, the same span aim() spends
# proving the mount, and short enough that nobody standing at the car notices.
CALIBRATE_TRIES = 6


def emit(payload, as_json):
    """Every message goes to one place, so the terminal and the web UI agree."""
    if as_json:
        sys.stdout.write(json.dumps(payload) + '\n')
    else:
        phase = payload.get('phase', '')
        message = payload.get('message', '')
        if payload.get('ready'):
            message = '$%.2f/hr %s  (pay $%.2f, %s min, %s mi)' % (
                payload['perHour'], payload['state'].upper(), payload['pay'],
                payload['minutes'], payload['miles'])
        sys.stdout.write('[%s] %s\n' % (phase, message))
    sys.stdout.flush()


def check(as_json):
    """Fail early and specifically, rather than deep inside a capture loop.

    Says so first. Importing cv2, numpy, pytesseract and picamera2 on a Pi is
    seconds of work — picamera2 alone pulls in libcamera — and this runs before
    anything else, so it is the first thing the driver waits through. It used
    to do that silently: `live.html` shows `PHASE_LABEL[phase]` and falls back
    to "WAITING FOR AN OFFER" for a phase it does not know, so a rig still
    working out whether OpenCV is installed claimed to be watching for offers.
    The label for this phase was already there and nothing ever sent it.
    """
    emit({'phase': 'check', 'message': 'checking the camera and the reader'}, as_json)
    missing = []
    for module, fix in (('cv2', 'sudo apt install -y python3-opencv'),
                        ('numpy', 'sudo apt install -y python3-numpy'),
                        ('pytesseract', 'pip3 install pytesseract --break-system-packages'),
                        ('picamera2', 'sudo apt install -y python3-picamera2')):
        try:
            __import__(module)
        except ImportError:
            missing.append('%s (%s)' % (module, fix))

    import shutil
    if not shutil.which('tesseract'):
        missing.append('tesseract (sudo apt install -y tesseract-ocr)')

    if missing:
        emit({'phase': 'error', 'message': 'missing: ' + '; '.join(missing)}, as_json)
        return False
    return True


def aim(as_json, port, timeout, min_card=None):
    """Serve the preview and wait for the mount to be good enough, then stop.

    Returns (source, drawn) once the frame has been big enough and sharp enough
    for several readings in a row — or as soon as the driver draws the box
    themselves, which is `drawn` and which skips the wait entirely. `drawn` is
    cropbox's (screen quad, card box) pair, kept as a pair so the card box
    cannot be dropped on the way to the config. (None, None) if the camera
    never came good.

    The hand-drawn box has to work from *here*, not only once scanning: the
    failure it exists for is a detector that never finds the phone, and this is
    the phase that never ends when that happens. Nothing gets written, the
    scanner never starts, and the live page says AIM THE CAMERA until the
    timeout — with no amount of moving the mount able to fix a reflection the
    detector prefers to the phone.
    """
    import camera as CAM
    import cropbox as CX
    import pipeline as PL
    import preview as PV
    from calibrate import MIN_CARD_PIXELS, SHARP_ROI

    try:
        source = PV.Source()
    except CAM.CameraBusy as e:
        emit({'phase': 'error', 'message': str(e)}, as_json)
        return None, None
    focus = getattr(source, 'focus', None)
    if focus and not focus.get('supported'):
        emit({'phase': 'aim', 'message': 'no working autofocus: ' + focus['reason']}, as_json)

    PV.Handler.source = source
    from http.server import ThreadingHTTPServer
    server = ThreadingHTTPServer(('0.0.0.0', port), PV.Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()

    emit({'phase': 'aim', 'message': 'not calibrated — open /live.html and move the mount '
          'until this says good, or draw the box to read yourself with ▣ Set box. '
          'The camera view there is live during aiming; port %d '
          'serves the same thing as a plain MJPEG stream if you want it full size.'
          % port, 'previewPort': port, 'canDrawBox': True}, as_json)

    floor = min_card or MIN_CARD_PIXELS
    good = 0
    # Both are intervals, so the monotonic clock: a Pi with no real-time clock
    # is aiming in 1970 until NTP steps it forward, and on the wall clock that
    # step ended the wait for a good frame at once — "gave up waiting" — with
    # the person still moving the mount (rpi/test_autopilot.py).
    started = time.monotonic()
    last_report = None
    try:
        while time.monotonic() - started < timeout:
            drawn = CX.take_request()
            if drawn is not None:
                emit({'phase': 'aim', 'message': 'box drawn by hand — calibrating on it'},
                     as_json)
                return source, drawn

            frame = source.frame()
            shown, card_px = PV.annotate(frame, source.scale_to_capture, source.lens_position)

            # Put the annotated frame where the live page looks for it. Aiming a
            # camera you cannot see is the worst part of building this rig, and
            # until now the only picture during this phase was on a second port
            # that the printed URL gave as "localhost" — which, from the phone
            # you are holding, is the phone. The page that is already telling
            # you to move the mount can show you the mount.
            PL.write_jpeg(SNAPSHOT, PL.resize_height(shown, 480))

            sharp = None
            spill = []
            if card_px:
                quad = PL.detect_screen_quad(frame)
                if quad is not None:
                    spill = PL.touches_edge(quad, frame.shape)
                    sharp = PV.sharpness(PL.crop(PL.warp(frame, quad, 600), SHARP_ROI))

            # Spill is reported, not refused. Backing off far enough to fit a
            # whole phone in a 4:3 frame drops the card to around 400px, and
            # the resolution is the thing that makes any of this work — so
            # clipping the map away is the right mount, not a broken one. What
            # used to depend on seeing the whole screen was the crop being a
            # fraction of it, and it no longer is: the crop is placed from the
            # card's measured share of whatever is in frame
            # (pipeline.card_share_of_quad), or is the box drawn by hand.
            ok = bool(card_px and card_px >= floor and sharp and sharp >= PV.SHARP_FLOOR)
            good = good + 1 if ok else 0

            now = time.monotonic()
            if last_report is None or now - last_report > 2:
                last_report = now
                emit({'phase': 'aim', 'cardPixels': card_px, 'sharpness': round(sharp) if sharp else None,
                      'stable': good, 'need': STABLE_READINGS, 'spill': spill,
                      'message': _aim_hint(card_px, sharp, floor, PV.SHARP_FLOOR, spill)}, as_json)

            if good >= STABLE_READINGS:
                emit({'phase': 'aim', 'message': 'mount looks good — calibrating'}, as_json)
                return source, None
            time.sleep(STABLE_INTERVAL)
    finally:
        server.shutdown()

    emit({'phase': 'error', 'message': 'gave up waiting for a good frame after %ds. '
          'If the outline never sat on the phone, draw the box to read yourself '
          'with ▣ Set box on /live.html.' % timeout}, as_json)
    source.close()
    return None, None


def _aim_hint(card_px, sharp, min_px, min_sharp, spill=()):
    if not card_px:
        return ('no phone screen found — it must be lit, in frame, and with some '
                'darker surround; a frame filled edge to edge cannot be told '
                'apart from the room')
    if card_px < min_px:
        return 'card is %d px, needs %d — move the camera closer' % (card_px, min_px)
    if not sharp or sharp < min_sharp:
        return 'card is big enough but blurry (%s) — adjust focus' % (round(sharp) if sharp else '?')
    if spill:
        return ('good: %d px, sharp %d — the %s of the screen is out of frame, which '
                'is fine as long as the whole offer card is visible'
                % (card_px, round(sharp), ' and '.join(spill)))
    return 'good: %d px, sharp %d' % (card_px, round(sharp))


def _measure_exposure(source, quad, as_json):
    """Find the exposure this particular phone does not ripple at.

    Every panel dims at its own frequency, so the right exposure is a property
    of the phone rather than of the camera, and the only way to know it is to
    try a few and watch. Measured on the warped screen so the banding being
    scored is the screen's, not the dashboard's.

    Falls back to the default — one 60Hz cycle, which is also two of 120 and
    four of 240 — if the camera will not take exposure settings at all.
    """
    import exposure as EX
    import pipeline as PL

    polarity = {'dark': None}

    def grab(exposure_us):
        # Everything the sensor and the ISP could move on their own, pinned —
        # not only the exposure. This sweep is the one measurement the whole
        # module rests on, and it compares candidates against each other: a
        # white-balance algorithm still walking between them, or a gain the
        # preview picked and nobody recorded, is a difference between rungs
        # that has nothing to do with the rung. Gain at 1.0 also makes `bright`
        # mean the same thing for every candidate.
        try:
            source.cam.set_controls({'AeEnable': False, 'AwbEnable': False,
                                     'AnalogueGain': 1.0,
                                     'ExposureTime': int(exposure_us)})
        except Exception:
            return []
        time.sleep(0.45)          # let the setting take effect before believing it
        frames = []
        for _ in range(3):
            frame = source.frame()
            warped = PL.warp(frame, quad, 400)
            grey = PL.to_grey(warped)
            # Every frame of every candidate turned the same way up. The banding
            # number is a comparison between frames — it is what changes from
            # one to the next — and a card that decided it was dark on one frame
            # and light on the next would score 200 against a threshold of 4,
            # condemning a perfectly good exposure. Settled on the first screen
            # seen and held for the whole measurement.
            if polarity['dark'] is None:
                polarity['dark'] = PL.is_dark_mode(grey)
            frames.append(grey)
        return frames

    # ...and the reader's own version of the same frame, handed over separately.
    #
    # This used to be what grab() returned, and the two photometric numbers in
    # exposure.score() were being taken off it. `preprocess` runs CLAHE, which
    # stretches local contrast to fill the range, and on a dark-mode card it
    # inverts first — so both numbers came back describing the picture CLAHE had
    # made rather than the light the sensor collected, and on a dark card both
    # ran backwards. Simulated in rpi/test_exposure.py's own harness — its card,
    # its geometry, its noise — at 120Hz, with the scene set so the card's white
    # sits at 205 at 16667us, and reproduced by the checks there:
    #
    #     us      bright raw / prepared     clipped raw / prepared
    #     1042        12 / 255                 0.000 / 0.514
    #     8333        77 / 244                 0.000 / 0.019
    #     16667      156 / 238                 0.000 / 0.000
    #     33333      255 / 222                 0.150 / 0.000
    #
    # Read down the prepared columns: the card gets DIMMER as the exposure
    # lengthens, and the rung that is genuinely blowing out a fifth of the frame
    # is the one the clipping guard passes while it rejects the black one.
    #
    # Banding stays on the prepared frames, which is where it has always been
    # measured, where every threshold in exposure.py was set, and where the
    # health line in scan_pi.py still measures it — so the two numbers a driver
    # can see called "banding" remain the same measurement. Moving it too was
    # tried and is worse in its own way. It is an absolute level difference, so
    # on a nearly-black picture a real ripple is a small number: across 32
    # sweeps of that harness, raw frames put a rung that bands onto the FALLBACK
    # LADDER 4 times — 1042us, an eighth of a 120Hz cycle, which AutoGain then
    # walks onto freely at run time — where preparing them first does so 0.
    def prepare(grey):
        return PL.preprocess(grey, dark=polarity['dark'])

    if source.cam is None:
        return EX.DEFAULT_EXPOSURE, 'no camera to measure with', ()

    # Every rung, not only the ones long enough to be elected. The short ones
    # are where a bright phone pushes the rig at run time, and they used to be
    # the only exposures it ever used without anyone having measured them on
    # this screen. Two extra seconds of calibration buys the whole ladder.
    chosen, report = EX.choose_exposure(
        grab, candidates=EX.DAYLIGHT_SAFE + EX.FLICKER_SAFE, prepare=prepare)
    if not report:
        return EX.DEFAULT_EXPOSURE, 'exposure not settable on this camera', ()

    best = [r for r in report if r['exposure'] == chosen]
    ladder = EX.quiet_ladder(report, ceiling=chosen)
    detail = '; '.join('%dus banding %.1f bright %.0f' % (r['exposure'], r['banding'], r['bright'])
                       for r in report)
    noisy = [r['exposure'] for r in report if r['exposure'] not in ladder
             and r['exposure'] < chosen]
    emit({'phase': 'calibrated',
          'message': 'exposure %dus (banding %.1f) — measured against this screen; '
                     'shorter rungs it may fall back to: %s%s. Tried %s'
                     % (chosen, best[0]['banding'] if best else -1,
                        ', '.join('%dus' % c for c in reversed(ladder) if c < chosen)
                        or 'none — this screen bands at every shorter exposure',
                        ('; ruled out %s for banding'
                         % ', '.join('%dus' % c for c in sorted(noisy, reverse=True)))
                        if noisy else '',
                        detail)}, as_json)
    return int(chosen), detail, ladder


def _frame_to_keep(source, as_json, drawn=None, floor=None):
    """Pick a frame worth calibrating on, out of several.

    aim() spends three seconds proving that the mount is big enough and sharp
    enough, several frames running — and then calibration grabbed one more frame
    and wrote that one down. Nothing checked it. The gap between the last frame
    that passed and the one that got written is exactly where a hand comes off
    the bracket, the phone dims a step, headlights swing across the dash, or the
    lens hunts once more; and unlike a bad read, a bad calibration is permanent.
    It is the quad every read of the shift is cropped from, and the driver's
    only sign is 'no offer on the screen to test against', which is also what a
    perfectly good calibration says when the phone happens to be idle.

    So: look at a few, score them the way aiming scored them, and keep the
    sharpest that clears the same floors. Returns (frame, quad, sharp, lens) or
    (None, None, None, None) with the reason already emitted.

    The lens comes back with the frame, and that is the whole reason it is
    returned rather than read off the source afterwards. `source.lens_position`
    is rewritten by every single frame the preview pulls, and calibrate_from
    pulls two dozen more through the exposure sweep before it writes the config
    — so the number that got written was the focus at the end of a run of
    forced exposure changes, not the focus the sharpest frame was taken at. The
    scanner then pins that number for the whole shift. A calibration that pins a
    focus nothing was ever judged at is the quiet version of a bad calibration:
    every read of the night is a little softer than it should be, and nothing
    says so.

    A hand-drawn box is never refused. It exists because the detector could not
    find the phone, so sending the driver back to the phase that failed them is
    no kind of answer — but the sharpest of six frames is still a better frame
    to pin their corners in than whichever one arrived first.
    """
    import numpy as np
    import cropbox as CX
    import pipeline as PL
    import preview as PV
    from calibrate import MIN_CARD_PIXELS, SHARP_ROI, card_source_pixels

    floor = floor or MIN_CARD_PIXELS
    best = (None, None, None, None)
    seen_quad = False
    small = None
    blurry = None

    for attempt in range(CALIBRATE_TRIES):
        if attempt:
            time.sleep(STABLE_INTERVAL)
        frame = source.frame()
        # Read with the frame, not afterwards. See the docstring: everything
        # below this loop moves the lens on and overwrites it.
        lens_now = getattr(source, 'lens_position', None)
        if drawn is not None:
            quad = np.array(CX.in_pixels(drawn, (frame.shape[1], frame.shape[0])),
                            dtype=np.float32)
        else:
            quad = PL.detect_screen_quad(frame)
            if quad is None:
                continue
        seen_quad = True
        sharp = PV.sharpness(PL.crop(PL.warp(frame, quad, 600), SHARP_ROI))

        if drawn is None:
            card_px = int(round(card_source_pixels(quad, frame.shape)
                                * source.scale_to_capture))
            if card_px < floor:
                small = card_px
                continue
            if sharp < PV.SHARP_FLOOR:
                blurry = sharp if blurry is None else max(blurry, sharp)
                continue

        if best[2] is None or sharp > best[2]:
            best = (frame, quad, sharp, lens_now)

    if best[0] is not None:
        return best

    # Refusing is the point. Writing a config from a frame that failed these
    # checks would look like success and read like nothing for the rest of the
    # night; leaving config.json unwritten sends the driver back to aiming,
    # which is a phase that tells them what is wrong every two seconds.
    if not seen_quad:
        why = 'lost the screen while calibrating'
    elif small is not None and blurry is None:
        why = ('the screen moved further away while calibrating — %d px, needs %d'
               % (small, floor))
    else:
        why = ('the picture went soft while calibrating (%s, needs %d) — '
               'check nothing is touching the mount'
               % (round(blurry) if blurry else '?', PV.SHARP_FLOOR))
    emit({'phase': 'error', 'message': why + '. Nothing was written; aim again.'},
         as_json)
    return None, None, None, None


def calibrate_from(source, as_json, drawn=None, floor=None):
    """Write config.json from a frame the preview has been checked against.

    Which frame that is, and why it is not simply the next one off the camera,
    is _frame_to_keep's business — but the consequence is this function's: given
    nothing good enough, it writes nothing at all and says so, because a wrong
    quad here is not one bad read, it is every read until someone re-aims.

    `drawn` is a box a person put on the live view, as fractions of the frame,
    paired with the card box they drew inside it (or None). Given one, nothing
    is detected: those corners are the calibration, the crop is the card box or
    all of the screen box, and the file records that a person chose it so the
    scanner does not track the box back onto whatever it thinks the screen is.
    """
    drawn, card = drawn if drawn is not None else (None, None)
    import cv2
    import cropbox as CX
    import pipeline as PL
    from calibrate import DEFAULT_ROI, card_source_pixels, load_existing

    frame, quad, _, lens_at = _frame_to_keep(source, as_json, drawn, floor)
    if frame is None:
        return False

    # The preview runs smaller than the scanner captures, so the corners have to
    # be scaled into capture coordinates or every read would be cropped wrong.
    scale = source.scale_to_capture
    quad_full = [[float(x * scale), float(y * scale)] for x, y in quad]

    exposure_us, why, ladder = _measure_exposure(source, quad, as_json)

    # Keep whatever the driver put in the file. Calibrating decides where the
    # phone is; it has no business deciding what an hour of their time is worth,
    # and there is no second copy of that on the Pi to put back afterwards.
    config = load_existing(CONFIG)
    config.update({
        'quad': quad_full,
        'cropBox': DEFAULT_ROI,
        'cardHeight': 900,
        'capture': {'width': source.capture_size[0], 'height': source.capture_size[1]},
        # The focus the kept frame was actually taken at, not whatever the lens
        # had drifted to by the end of the exposure sweep above. The scanner
        # pins this for the whole shift.
        'lensPosition': lens_at,
        'exposureTime': exposure_us,
        'exposureWhy': why,
        # Machine-readable, because `exposureWhy` above is prose and the run
        # loop needs the answer rather than the sentence. These are the rungs
        # this screen measured quiet: the only ones a bright phone may push the
        # exposure onto. Without them the fallback is a guess about panels in
        # general, and on a 60Hz phone the first guess below the calibrated
        # value is the one that makes the screen ripple.
        'exposureLadder': [int(c) for c in ladder],
    })
    # One definition, in calibrate. Written out by hand in both places these
    # could drift apart, and the only symptom would be a driver's money quietly
    # changing depending on which path first wrote their config.
    import calibrate as CAL
    config.setdefault('settings', dict(CAL.SEED_SETTINGS))
    # Where the screen had drifted to is measured against corners that no
    # longer exist, so it cannot survive a re-aim.
    config.pop('trackedQuad', None)
    # A box drawn by hand pins the crop and says so, which is three keys that
    # only make sense together — so they are written in one place, by the module
    # that also reads them back.
    roi = DEFAULT_ROI
    share = None
    if drawn is not None:
        CX.apply_to_config(config, drawn, source.capture_size, card)
        roi, share = (card or CX.PIN_WHOLE), CX.card_share(card)
    else:
        config.pop(CX.MANUAL_KEY, None)
    from calibrate import write_config
    write_config(CONFIG, config)

    # The preview has to be the reader's own picture, not a re-creation of it.
    # Composed the way the scanner composes it, using this frame and the
    # corners found in it — the aiming stream is half the capture's width, so
    # this is softer than a real read, but it is framed identically. Warping
    # the whole screen and calling it "what tesseract will be handed" stopped
    # being true when the crop started being placed per read, and this file is
    # the one thing a driver is told to look at before trusting the mount.
    preview_path = os.path.join(HERE, 'config-preview.png')
    probe = PL.Scanner(quad=quad, roi=roi, card_height=900, card_share=share)
    checked = probe.read(frame)
    cv2.imwrite(preview_path, checked['card'])
    read = checked['parsed']

    # How much of the sensor the text sits on. Half a screen is the card when
    # the detector found a screen; all of it is the card when a person drew the
    # box round one — or the card box's share of it, when one was drawn inside —
    # and putting the same halving on both would report a hand-drawn box as
    # half the size it is.
    card_px = int(round((PL.screen_height_px(quad, frame.shape) * CX.card_share(card)
                         if drawn is not None
                         else card_source_pixels(quad, frame.shape)) * scale))

    # Say whether the calibration can actually read, while the driver is still
    # standing at the car. "wrote config.json" is not the same claim.
    got = ('read $%.2f, %s min, %s mi from this frame'
           % (read['pay'], read['minutes'], read['miles']) if read['complete']
           else 'no offer on the screen to test against — check the preview by eye')
    emit({'phase': 'calibrated',
          'cardPixels': card_px,
          'read': read['complete'],
          'manualBox': drawn is not None,
          'message': 'wrote config.json (preview at rpi/config-preview.png)%s; %s'
                     % (' from the box you drew' if drawn is not None else '', got)}, as_json)
    return True


def scan(as_json, speak, extra_args):
    """Hand over to the scanner, replacing this process so there is one to stop."""
    args = [sys.executable, os.path.join(HERE, 'scan_pi.py')]
    if as_json:
        args.append('--json')
    if speak:
        args.append('--speak')
    args.extend(extra_args)
    emit({'phase': 'scanning', 'message': 'starting scanner'}, as_json)
    sys.stdout.flush()
    # execv keeps the process, so the camera lock this process holds has to go
    # first or the scanner would find the camera busy with itself.
    try:
        import camera as CAM
        if CAM._lock_handle:
            CAM._lock_handle.close()
            CAM._lock_handle = None
    except Exception:
        pass
    # execv passes this environment on. Anything pointing into /tmp came from
    # picamera2 writing a tuning file for this process, and will be gone before
    # the scanner reads it.
    tuning = os.environ.get('LIBCAMERA_RPI_TUNING_FILE', '')
    if tuning.startswith('/tmp/'):
        os.environ.pop('LIBCAMERA_RPI_TUNING_FILE', None)
    os.execv(sys.executable, args)


def _usable_config(path):
    """True when the config exists AND can be read back as an object."""
    try:
        with open(path) as fh:
            return isinstance(json.load(fh), dict)
    except (IOError, OSError, ValueError):
        return False


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument('--json', action='store_true', help='machine-readable output')
    ap.add_argument('--speak', action='store_true', help='say verdicts aloud')
    ap.add_argument('--recalibrate', action='store_true', help='ignore any existing calibration')
    ap.add_argument('--preview-port', type=int, default=8081)
    ap.add_argument('--min-card', type=int, default=None,
                    help='override the card-height floor in sensor pixels')
    ap.add_argument('--aim-timeout', type=int, default=900,
                    help='seconds to wait for a good mount before giving up')
    args, extra = ap.parse_known_args()

    if not check(args.json):
        return 1

    # Deleting the file was the old way to force a re-aim, and it took the
    # driver's target and running costs with it — calibrate_from can only
    # preserve settings that are still there to read. Forcing the branch
    # directly leaves the file, and its settings, in place.
    # Readable, not merely present. A config.json that exists and does not
    # parse used to be a permanent brick: this branch was skipped, scan_pi died
    # on json.load, the supervisor restarted it forever, and the only repair was
    # ssh. calibrate.load_existing has always treated unreadable as absent, and
    # the aim/calibrate path below already handles absent perfectly well.
    if args.recalibrate or not _usable_config(CONFIG):
        source, drawn = aim(args.json, args.preview_port, args.aim_timeout, args.min_card)
        if source is None:
            return 1
        ok = calibrate_from(source, args.json, drawn, args.min_card)
        # The scanner needs the camera, and only one process may hold it.
        source.close()
        time.sleep(1.0)
        if not ok:
            return 1
    else:
        emit({'phase': 'calibrated', 'message': 'using existing rpi/config.json'}, args.json)

    scan(args.json, args.speak, extra)
    return 0


if __name__ == '__main__':
    sys.exit(main())
