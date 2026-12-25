"""Frame in, verdict out. No camera dependency, so it runs and is tested off-Pi.

The speed of this thing comes from what it refuses to do:

  * it does not OCR while nothing is changing (a cheap motion gate),
  * it does not OCR a moving frame (waits for the picture to settle),
  * it does not OCR the whole sensor frame (warps to just the phone screen),
  * it does not OCR at 16MP (downscales to the smallest size that keeps a
    decimal point legible),
  * and it does not spend a third of each read compressing a PNG nobody wants
    (see stage_for_ocr).

Tesseract's cost is mostly the recogniser walking the text, not the image:
2.4 times the pixels — 1.83MP against 0.76MP — measured 26% more time. So the
wins are in not running it, and in not making it read the same page twice (see
OCR_CONFIG) — not in shaving pixels off a picture it was going to read either
way.

...and the largest one was in not *starting* it. That paragraph was written
about a `tesseract` process spawned per read, and a fresh process re-loads and
unpacks the LSTM model before it looks at a pixel: 81.8ms of a 129.1ms read, or
63% of it, and paid again on each of the four (median) to fourteen (worst) reads
merged into one stored offer. The engine is now initialised once and kept — same
library, same model, byte-identical output — and a whole read went from 187.1ms
to 88.3ms. See _Tesseract.
"""

import atexit
import ctypes
import math
import os
import queue
import shlex
import tempfile
import threading
import time
from concurrent import futures

import cv2
import numpy as np

# OpenMP pinned to one thread per tesseract instance, always, and set here
# because here is the last moment it can be: tesseract now runs inside this
# process (see _Tesseract) and libgomp reads the environment when it first
# starts a parallel region, not when a subprocess is spawned. Importing this
# module is what loads the library, so this has to be above that import.
#
# Two reads at once need it or they fight over all four cores: unpinned, a pair
# measured 46 seconds against 435ms sequential. It is unconditional because a
# single read is not alone on the machine either — it runs beside the camera
# loop, which is capturing, gating, tracking and writing the live view
# throughout, so an unpinned tesseract spreading over four cores takes them from
# the thing whose whole purpose is to keep going during a read. Pinning costs a
# single read nothing measurable.
#
# setdefault, so an explicit setting still wins.
OMP_THREAD_LIMIT = os.environ.setdefault('OMP_THREAD_LIMIT', '1')

# ...AND OPENCV'S OWN POOL HELD TO TWO, for the same reason from the other side.
#
# Left alone, OpenCV sizes its pool to every core and splits each warp, resize
# and cvtColor across all of them — on the camera loop, the phone view's
# 12-megabyte warp up to thirty times a second, and on the reader threads every
# card's warp and preprocess. On the owner's Pi (10 Dec 2026) the scanner went
# up to ~200% CPU with four tesseracts reading at once (OCR_SLOTS), Chromium
# and node beside it, and composing one phone-view frame took 23 ms where this
# development box says 5-9: a call split four ways finishes when its last
# quarter does, and on a machine whose four cores are all taken that quarter
# waits behind a tesseract's time slice.
#
# Two, not one. Measured here (4 cores, the phone view's warp to 1000 px, the
# 800 px resize and the JPEG of a 2328x1748 frame, 60 frames): 10.7 ms a frame
# on one thread, 6.4 on two, 4.6 on four, idle; CPU spent per frame 14.3,
# 14.9 and 16.6 ms. One would roughly double the loop's compose on the Pi,
# where 23 ms is already most of the 33 ms a thirty-a-second view has; two
# keeps most of the speed and takes at most one core besides the caller's
# from whatever else is running. What this box could NOT show is the Pi's
# contention — four busy loops beside it left four threads still the fastest
# (8.1 ms against 11.1 on two) — so the Pi's own numbers decide, and the
# health line's phone-view compose time is where they will show.
#
# Process-wide: OpenCV has one pool, and a parallel call made while it is busy
# runs on its caller's thread alone, so the reader's warps — already one per
# reader thread — lose nothing they were getting.
#
# UBERSCAN_CV_THREADS in the environment sets another count, in the spirit of
# UBERSCAN_OCR_SLOTS; 0 is OpenCV's own meaning, everything on the caller's
# thread. A value that is not a whole number at or above 0 is ignored.
CV_THREADS = 2


def _cv_threads_from_env(default=CV_THREADS, env=None):
    """The OpenCV threads asked for by UBERSCAN_CV_THREADS, else `default`."""
    raw = str((os.environ if env is None else env).get('UBERSCAN_CV_THREADS', '')).strip()
    try:
        n = int(raw)
    except ValueError:
        return default
    return n if n >= 0 else default


cv2.setNumThreads(_cv_threads_from_env())

import pytesseract                                            # noqa: E402

try:
    from . import offer_parser as OP
    from . import cardfind as CF
except ImportError:  # running as a plain script
    import offer_parser as OP
    import cardfind as CF


# --- tuning ---------------------------------------------------------------

MOTION_SIZE = (160, 120)   # the gate runs on a thumbnail; it is nearly free
CHANGE_T = 6.0             # mean abs difference that counts as "something happened"
STILL_T = 2.0              # ...and below which the picture has settled again
CARD_HEIGHT = 1100         # canonical warp height; the decimal point needs this
# tessedit_do_invert=0 is the one engine switch worth setting. When a page
# scores badly, tesseract runs the whole thing again inverted in case it was
# white-on-black — and preprocess() hands it dark text on a light card every
# single time, so that second pass can never help and is pure cost. It is paid
# exactly where it hurts most, on the reads that fail: a map costs 282ms with
# the retry and 211 without, a dark screen 199 against 154. Half of a driving
# shift's reads are of something that is not an offer.
OCR_CONFIG = '--oem 1 --psm 6 -c tessedit_do_invert=0'

# ...and what to try when that reading came back with a journey but no payout.
#
# psm 6 is told the image is one uniform block of text. An offer card is not:
# the payout is set two or three times the size of every other line, and layout
# analysis sometimes decides an outlier that large is not part of the block and
# drops it. The rest of the card reads perfectly, so the failure is silent — a
# close, clean, well-lit mount returned "Guaranteed (incl. tip) / 6 items /
# 34 min (3.6 mi) total" with no money on it at all. Measured over rendered
# cards at eight mount distances, psm 6 lost the payout on 6 of 32 otherwise
# perfect frames.
#
# psm 4 is "a single column of text of variable sizes", which is exactly what an
# offer card is, and it read all 32. It is not the default only because that is
# a bigger claim than this evidence supports: on frames degraded the way a
# windscreen degrades them — banding, glare, defocus, a dimmed screen — the two
# measure the same, and none of this was checked against real captures. So the
# second mode is used as a *retry*, on the one shape of failure it is known to
# fix, where it cannot regress any read that works today.
RECOVER_CONFIG = '--oem 1 --psm 4 -c tessedit_do_invert=0'

# How tall the card image handed to tesseract should be, whatever the mount
# gives us. This is the single highest-value number in the file.
#
# Tesseract is trained on scanned text and wants roughly a 20px x-height; below
# that its accuracy falls off a cliff. A phone card measuring a healthy 420px on
# the sensor, cropped out of a screen warped to 900, arrives about 450px tall
# with eight lines of text on it — an x-height near 10px, squarely in the bad
# regime. Interpolating it up adds no information, but it puts the strokes back
# on the grid the engine expects, and measured over a synthetic sweep of card
# sizes and noise it took exact reads from 12/36 to 29/36. The cost is roughly
# +60% on the OCR call, which is the cheapest accuracy ever sold.
#
# Sharpening and binarising were tried here too and both made things markedly
# worse: an unsharp mask eats the thin "$" and Otsu closes up the small digits.
OCR_CARD_HEIGHT = 900

# How much of a phone screen the offer card itself occupies. Used to turn the
# card target above into a warp height for the whole screen, so that the size of
# the text handed to the reader is a property of the card and not of however
# much slack the crop happens to be carrying around it.
CARD_SHARE = 0.5

# Corner-finding runs on a thumbnail this wide. A phone's outline is a coarse
# feature, so the answer is the same to within a pixel once scaled back, and it
# costs about a tenth as much — which is what makes re-checking it while
# scanning affordable.
DETECT_WIDTH = 640


def detect_screen_quad(frame, min_area_frac=0.05, max_area_frac=0.90, work_width=None):
    """Find the phone screen: in a dark car it is the bright rectangle.

    A result covering nearly the whole frame is rejected. Otsu splits an image
    into light and dark whatever is in it, so a scene with no dark surround
    "finds" a screen the size of the picture — and calibrating on that makes the
    card region an arbitrary strip of the room. Better to report no screen and
    say why than to lock in a frame-shaped one.

    `work_width` detects on a thumbnail and scales the corners back up, for
    callers that run this repeatedly rather than once.
    """
    src = frame
    scale = 1.0
    if work_width and frame.shape[1] > work_width:
        scale = work_width / float(frame.shape[1])
        src = cv2.resize(frame, (int(work_width), max(1, int(round(frame.shape[0] * scale)))),
                         interpolation=cv2.INTER_AREA)

    quad = _detect_quad(src, min_area_frac, max_area_frac)
    return None if quad is None else quad / scale


# How much taller than wide a candidate has to be. A phone in portrait is about
# 2:1; a windscreen, a bonnet reflection and the strip of sky above the dash are
# all far wider than they are tall. Generous enough for a phone clipped by the
# frame or seen at an angle, which is why it is not near 2.0.
UPRIGHT = 0.90

# Thresholds to try, in order, as percentiles of the frame's own brightness.
#
# Otsu first, because in the case this rig was built for — a lit phone in a dark
# car — it is exactly right and nothing beats it. But Otsu splits whatever it is
# given into light and dark, and through a windscreen at sunset the bright half
# is the sky, the glass, the bonnet AND the phone, all one blob: measured on a
# rendered sunset it chose 120 on a frame averaging 170 and returned a single
# contour covering 80% of the picture, which the frame-shaped guard then threw
# away. The rig reported "screen not visible" with the offer plainly in view.
#
# So when Otsu's answer is not shaped like a phone, the threshold climbs. Each
# step keeps only a brighter slice, and a phone card — which is white — survives
# further up than sky, glass or paintwork.
# The low rungs are not padding. The gap between Otsu and the 70th percentile is
# where a whole phone gets lost: on the rendered sunset Otsu chose 120 and the
# 70th chose 233, and 233 is a hair above the grey of the map panel at the top of
# an offer screen. So the ladder skipped from "the sky, the glass and the phone,
# all one blob" straight to "the white card only" with nothing in between, and
# what it locked onto was the card panel rather than the screen. Every fraction
# downstream is measured against the quad, so a quad that is the card is not a
# smaller error than no quad — it is a crop placed from the wrong rectangle, and
# it read the journey off the card and lost the payout. With 55 and 62 in the
# ladder the same scene finds the whole phone at every mount distance tried.
BRIGHT_LEVELS = (55, 62, 70, 80, 86, 91, 95, 97)


def _looks_like_a_phone(contour, shape, min_area_frac, max_area_frac):
    """Could this contour be a phone screen, on size and proportion alone?"""
    h, w = shape[:2]
    area = cv2.contourArea(contour)
    if area < h * w * min_area_frac or area > h * w * max_area_frac:
        return False
    bx, by, bw, bh = cv2.boundingRect(contour)
    # A phone stood in portrait can fill the frame's height, but it cannot also
    # fill its width — the frame is 4:3 and the phone is about 1:2. Something
    # spanning both dimensions is the picture itself, not a screen in it, which
    # is what Otsu returns when the scene has no darker surround to split off.
    if bw > w * 0.95 and bh > h * 0.95:
        return False
    # ...and it is taller than it is wide, which the sky above a dashboard and
    # the Accept bar below the card both are not.
    return bh >= bw * UPRIGHT


def _quad_of(contour):
    peri = cv2.arcLength(contour, True)
    for eps in (0.02, 0.03, 0.05, 0.08):
        approx = cv2.approxPolyDP(contour, eps * peri, True)
        if len(approx) == 4:
            return order_quad(approx.reshape(4, 2).astype(np.float32))
    # Not a clean quadrilateral: fall back to the rotated bounding box.
    return order_quad(cv2.boxPoints(cv2.minAreaRect(contour)).astype(np.float32))


def _pick(contours, shape, min_area_frac, max_area_frac):
    """The candidate most likely to be the card the driver is holding up.

    Nearest the middle, not biggest. The driver aims the card at the centre of
    the frame — it is the one thing about the scene they control — so distance
    from the centre is better evidence than area, and it is evidence that does
    not go stale the way a stored position does. Preferring size instead is what
    let the outline wander onto a lit dashboard panel, a window at dusk, or a
    passenger's own screen, every one of which can be bigger than the phone.
    """
    h, w = shape[:2]
    centre = np.array([w / 2.0, h / 2.0], dtype=np.float32)
    fits = [c for c in contours
            if _looks_like_a_phone(c, shape, min_area_frac, max_area_frac)]
    if not fits:
        return None

    def score(contour):
        m = cv2.moments(contour)
        if m['m00'] <= 0:
            return 1e9
        middle = np.array([m['m10'] / m['m00'], m['m01'] / m['m00']], dtype=np.float32)
        # As a fraction of the frame, so it means the same on a thumbnail as on
        # a sensor frame. A candidate the centre actually falls inside is
        # preferred outright, since that is a stronger statement than being
        # merely close to it.
        away = float(np.linalg.norm(middle - centre)) / max(w, h)
        holds = cv2.pointPolygonTest(contour, (centre[0], centre[1]), False) >= 0
        return away - (1.0 if holds else 0.0)

    return min(fits, key=score)


# Thresholds for the second pass, as percentiles of how far each pixel is from
# the cabin — see _different_from_cabin.
DIFFERENCE_LEVELS = (60, 70, 78, 85, 90, 94)

# How much of the frame's edge is taken as surround rather than subject.
CABIN_BORDER = 0.10


def _cabin_level(gray, border=CABIN_BORDER):
    """The surround's own brightness, taken from the frame's outer ring.

    The driver aims the card at the middle of the frame, so the edge of it is
    the one part that is nearly always car rather than phone. Median rather than
    mean, because a ring that clips the corner of a bright screen should not
    drag the answer with it.
    """
    h, w = gray.shape[:2]
    bh, bw = max(1, int(h * border)), max(1, int(w * border))
    ring = np.concatenate([gray[:bh].ravel(), gray[-bh:].ravel(),
                           gray[:, :bw].ravel(), gray[:, -bw:].ravel()])
    return float(np.median(ring))


def _search(gray, kernel, shape, min_area_frac, max_area_frac, masks):
    for values, cut in masks:
        mask = (values > cut).astype(np.uint8) * 255
        mask = cv2.morphologyEx(mask, cv2.MORPH_CLOSE, kernel)
        contours, _ = cv2.findContours(mask, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_SIMPLE)
        best = _pick(contours, shape, min_area_frac, max_area_frac)
        if best is not None:
            return best
    return None


def _brighter_than_the_car(gray, kernel, shape, min_area_frac, max_area_frac):
    """The original search: the screen is the bright thing in a dark cabin."""
    masks = []
    otsu, _ = cv2.threshold(gray, 0, 255, cv2.THRESH_BINARY + cv2.THRESH_OTSU)
    masks.append((gray, otsu))
    # All of them in one call, which is one sort rather than eight. Measured at
    # 1.13ms each against 1.3ms for the lot, and this runs every 0.4s on a Pi
    # while it is also trying to read.
    for cut in np.percentile(gray, BRIGHT_LEVELS):
        # Nothing left to separate: every remaining step would only crop the
        # same blob smaller.
        if float(cut) >= 254.0:
            break
        masks.append((gray, float(cut)))
    return _search(gray, kernel, shape, min_area_frac, max_area_frac, masks)


def _different_from_the_car(gray, kernel, shape, min_area_frac, max_area_frac):
    """The screen is whatever does not look like the cabin, either way up.

    A dark-mode offer card breaks the brightness premise outright, and not by
    being dim — by *straddling* the cabin. Measured on a rendered dark card, the
    map above the sheet sits at grey 44 and the sheet itself at 19, so with a
    car interior anywhere between them no single threshold can hold both halves
    of one screen. What the brightness ladder returns in that case is not
    nothing, which would at least be honest: it is the map, at the full width of
    the phone and 47% of its height, on every check, indefinitely. The crop is a
    fraction of the corners, so the reader is then handed a piece of the map and
    the card is never looked at.

    Distance from the cabin holds both halves, because neither of them looks
    like upholstery. It is a weaker assumption than the brightness one and true
    more often — but not always: it needs the frame's edge to actually *be*
    cabin, which stops being true on a very close mount, and it has nothing to
    measure against when the whole frame is blown-out windscreen. So it does not
    replace the brightness search. See _detect_quad for how the two are put
    together.
    """
    # absdiff against a constant image rather than a float subtract, so this
    # stays in uint8 and does it in one pass. Worth having but not worth much:
    # the cost of this search is the percentile (1.3ms) and the threshold and
    # contour rounds, not the subtraction. What the whole second search costs,
    # measured on the 640px thumbnail the loop uses, is 2.6ms against the
    # brightness search's 3.6ms, plus 0.4ms for the ink test when both find
    # something — about 3ms on top of a 9.6ms check, of which 6.3ms is the
    # resize that happens either way.
    diff = cv2.absdiff(gray, np.full_like(gray, int(round(_cabin_level(gray)))))
    masks = []
    seen = set()
    for cut in np.percentile(diff, DIFFERENCE_LEVELS):
        # A cut of zero is kept, not skipped. It looked like the degenerate case
        # — "nothing here differs from the cabin" — and it is the opposite: an
        # evenly-lit interior puts most of this image at exactly nought, so every
        # percentile below the phone's own share lands on zero, and `differs from
        # the cabin at all` is then precisely the right question to ask. Skipping
        # it threw away the only level that worked and left the search finding
        # the map again. If there really is nothing there, the mask comes out
        # empty and the search moves on by itself.
        key = round(float(cut), 3)
        if key in seen:
            continue
        seen.add(key)
        masks.append((diff, float(cut)))
    return _search(gray, kernel, shape, min_area_frac, max_area_frac, masks)


# How much of the smaller answer has to lie inside the bigger one before the two
# searches count as having found the same screen.
#
# Overlap rather than containment, which was the first thing tried and was too
# strict to be useful: on a dark card at a mid-grey cabin the brightness search
# returned a box 826 wide against the difference search's 762, because it bled a
# little into the upholstery either side. Same phone, 90% of one sitting inside
# the other, and neither containing it — so the test said "different things",
# the tie went to seniority, and the answer was the map again.
SAME_SCREEN_OVERLAP = 0.70


def _same_screen(a, b):
    """Do these two answers describe one screen, one of them clipped?"""
    ax, ay, aw, ah = cv2.boundingRect(a)
    bx, by, bw, bh = cv2.boundingRect(b)
    ix = max(0, min(ax + aw, bx + bw) - max(ax, bx))
    iy = max(0, min(ay + ah, by + bh) - max(ay, by))
    smaller = min(aw * ah, bw * bh)
    return smaller > 0 and (ix * iy) / float(smaller) >= SAME_SCREEN_OVERLAP


# How much taller the second opinion has to be before it is worth considering.
#
# Not "taller at all", which was the first attempt and cost accuracy on every
# ordinary frame: the difference mask carries a small halo from the blur, so on
# a plainly-lit phone it returns a box about 1% bigger than the brightness
# search's — which is exact — and preferring it moved every detected corner a
# few pixels out.
MATERIALLY_TALLER = 1.15

# ...and how much of the disputed region has to be ink before it is believed.
#
# Height alone is not enough, and this is the case that proves it: a phone sits
# in a black case in a cradle, and the difference search does not find the
# screen at all — it finds the *phone*, body and all. Measured on a lit screen
# at 240x619 inside a case at 306x766, the brightness search returned the screen
# exactly and the difference search returned the case, 25% taller, which sailed
# past a height test and took over. Every crop fraction downstream is measured
# off those corners, so that is not a near miss, it is reading a rectangle a
# quarter of which is plastic.
#
# So the question is not "is the other answer bigger" but "is what it adds more
# screen?" — and a screen, dark mode or not, has writing on it while a phone
# case does not. Measured over the region one answer claims and the other does
# not, eroded away from the seam so the boundary between them is not what gets
# measured: a case scores 0.000 whatever colour it or the upholstery is, and a
# dark offer sheet scores 0.116 to 0.145. There is nothing in between to worry
# about, so this sits low enough to be safe from a card with little text on it
# and high enough that a highlight on glossy plastic cannot reach it.
INK_SHARE = 0.04
INK_ABOVE = 55          # levels above the disputed region's own background
INK_SEAM = 0.02         # how far to pull back from the boundary, as frame width


def _height(contour):
    return cv2.boundingRect(contour)[3]


def _writing_in_the_difference(gray, outer, inner):
    """How much of what `outer` adds to `inner` is ink rather than blank.

    Returns 0.0 when there is not enough of it to judge, which keeps the
    brightness answer — the conservative direction, since that is the one with a
    shift's worth of road behind it.
    """
    claimed = np.zeros(gray.shape[:2], np.uint8)
    cv2.drawContours(claimed, [outer], -1, 255, -1)
    held = np.zeros_like(claimed)
    cv2.drawContours(held, [inner], -1, 255, -1)
    extra = cv2.bitwise_and(claimed, cv2.bitwise_not(held))
    # The seam between two answers of the same thing is all boundary, and a
    # boundary has all the contrast in the picture across it. Without this the
    # case scored 75 levels of range and looked a lot like a card.
    e = max(3, (int(gray.shape[1] * INK_SEAM) | 1))
    extra = cv2.erode(extra, cv2.getStructuringElement(cv2.MORPH_RECT, (e, e)))
    pixels = gray[extra > 0]
    if pixels.size < 400:
        return 0.0
    background = float(np.median(pixels))
    return float(np.count_nonzero(pixels > background + INK_ABOVE)) / pixels.size


def _detect_quad(frame, min_area_frac, max_area_frac):
    gray = cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else frame
    gray = cv2.GaussianBlur(gray, (7, 7), 0)
    # The closing kernel is a fraction of the frame so it means the same thing
    # whether this ran on the sensor image or a thumbnail of it.
    k = max(3, (int(frame.shape[1] * 0.011) | 1))
    kernel = cv2.getStructuringElement(cv2.MORPH_RECT, (k, k))
    shape = frame.shape

    lit = _brighter_than_the_car(gray, kernel, shape, min_area_frac, max_area_frac)
    other = _different_from_the_car(gray, kernel, shape, min_area_frac, max_area_frac)
    if lit is None and other is None:
        return None
    if lit is None or other is None:
        return _quad_of(lit if other is None else other)

    # Two answers about one screen, one of them clipped. The brightness search
    # keeps it unless the other is both materially taller AND what it adds has
    # writing on it — the second half being what tells a dark offer sheet, which
    # is more screen, from a phone case, which is not.
    #
    # When they do not overlap at all they are looking at different things, and
    # the brightness search wins on seniority: it is the one with a shift's worth
    # of road behind it, and the disagreement is rare enough not to guess at.
    if (_same_screen(lit, other)
            and _height(other) >= _height(lit) * MATERIALLY_TALLER
            and _writing_in_the_difference(gray, other, lit) >= INK_SHARE):
        return _quad_of(other)
    return _quad_of(lit)


# A screen this close to the frame edge is probably continuing past it.
EDGE_MARGIN = 0.012


def touches_edge(quad, shape, margin=EDGE_MARGIN):
    """Which frame edges the screen runs into. Empty when it fits.

    Worth knowing, but *not* worth refusing over, and the difference matters.

    A screen running off the frame used to be treated as a fault, on the
    grounds that everything downstream was measured against a screen that was
    not the whole screen — the crop landing somewhere arbitrary, the card
    height inflated, the warp the wrong shape. All true, and all of it was
    really one fault: the crop was a *fraction of the detected quad*, so it
    only meant anything if the quad was the whole screen.

    Backing off far enough to fix that is not free. A phone is about 2.15 times
    taller than it is wide and the frame is 4:3, so fitting all of it makes the
    width the constraint and drops the card to around 400px — the floor, from
    a mount that used to have 870. Clipping the map away is precisely what buys
    the resolution that makes the text readable.

    So the crop is placed from the measured geometry instead — see
    card_share_of_quad and centred_roi — which does not care how much of the
    screen is visible, and this is a note rather than a rule.
    """
    q = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    h, w = shape[:2]
    mx, my = w * margin, h * margin
    hit = []
    if q[:, 1].min() <= my:
        hit.append('top')
    if q[:, 1].max() >= h - 1 - my:
        hit.append('bottom')
    if q[:, 0].min() <= mx:
        hit.append('left')
    if q[:, 0].max() >= w - 1 - mx:
        hit.append('right')
    return hit


# How much taller than wide a phone screen is. Used only to size a screen that
# runs off the frame, where its height cannot be measured directly. Modern
# phones are 18:9 through 20:9, so assume the shortest: guessing low makes a
# clipped mount read smaller than it is, and everything downstream would rather
# under-read the card than over-read it.
PHONE_ASPECT = 2.0


def screen_height_px(quad, shape=None):
    """How tall the whole phone screen is, in the units the quad is drawn in.

    The quad's own height, until the screen runs off the frame — at which point
    the quad stops at the frame edge and its height is the *frame's*, not the
    phone's. Then the only intact measurement left is across the screen, so the
    height comes from the width.
    """
    q = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    down = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2.0
    if shape is None or not touches_edge(q, shape):
        return float(down)
    across = (np.linalg.norm(q[1] - q[0]) + np.linalg.norm(q[2] - q[3])) / 2.0
    return float(max(down, across * PHONE_ASPECT))


def card_share_of_quad(quad, shape=None):
    """What fraction of the detected quad the offer card takes up.

    CARD_SHARE is the card's share of a whole *screen*. The quad is the whole
    screen only when the whole screen is in frame, and on the mount that
    actually works it is not — so anywhere the quad's own height is the thing
    being divided up, this is the number, not the constant.

    Getting this wrong does not look wrong, it just costs. A rig logged corners
    spanning 1690 rows of a 1748-row frame with the top of the phone off the
    edge: a quad that is 86% card, treated as 50% card. Every read warped the
    screen 1.7x taller than it needed to be — 2.6 megapixels where 0.9 would
    do — and since tesseract's cost is linear in pixels and there is a ceiling
    on what it will be handed (MAX_OCR_PIXELS), the picture was then shrunk
    back down again. Same text, three times the work, and on a narrow crop the
    shrinking took the payout below the size it can be read at, so the crop
    that was meant to be the fast one was the one that could not read.
    """
    q = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    down = (np.linalg.norm(q[3] - q[0]) + np.linalg.norm(q[2] - q[1])) / 2.0
    if down <= 0:
        return CARD_SHARE
    share = screen_height_px(q, shape) * CARD_SHARE / down
    # Never below the whole-screen assumption: that is the unclipped answer and
    # the conservative one. Never above 1.0: the card cannot exceed the quad.
    return float(min(1.0, max(CARD_SHARE, share)))


def quad_window(image, quad, scale=(1.0, 1.0)):
    """The part of `image` the screen covers — its bounding box, clamped.

    A box rather than a warp because the callers that want this want it often
    and cheaply, and for measuring light a box is as good: the few corner
    pixels it picks up outside a slightly rotated screen are the same few every
    frame. `scale` divides quad coordinates into this image's, for callers
    working on the small preview stream rather than the capture.

    Returns the whole image, rather than nothing, when the box comes out empty.
    """
    q = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    h, w = image.shape[:2]
    x0 = int(max(0, np.floor(q[:, 0].min() / scale[0])))
    x1 = int(min(w, np.ceil(q[:, 0].max() / scale[0])))
    y0 = int(max(0, np.floor(q[:, 1].min() / scale[1])))
    y1 = int(min(h, np.ceil(q[:, 1].max() / scale[1])))
    if x1 - x0 < 2 or y1 - y0 < 2:
        return image
    return image[y0:y1, x0:x1]


# The read's window round the screen (read_window): this many sensor pixels of
# margin past the quad's bounding box on every side, and each edge moved out to
# a multiple of READ_ALIGN. The warp's bilinear sampling reaches one pixel past
# a corner at most, so 16 is room and to spare; the alignment keeps the window
# from changing shape on every 35% ease the tracker makes (track.py's EASE):
# a quad that drifts a few pixels usually lands on the same multiples of 32.
READ_MARGIN = 16
READ_ALIGN = 32


def read_window(quad, sensor_wh, margin=READ_MARGIN, align=READ_ALIGN):
    """The part of the sensor frame a read needs: (x0, y0, x1, y1), the quad's
    bounding box with `margin` round it, each edge moved out to a multiple of
    `align`, clamped to the sensor (`sensor_wh`, its width and height) — or
    None, which means copy the whole frame, as every read did before lite's
    crop.

    None for no quad, one that is not four finite corners, one with no area
    to speak of (under two pixels across or down), one wholly off the sensor,
    and one whose window would be the whole sensor anyway: no saving there,
    and the whole frame keeps that read on the path every read took before.

    It decides nothing a driver is told. It says which pixels are copied out
    of the camera's buffer; what the read does with them is Scanner._look's,
    against the same corners (Geometry.origin), and a window that holds every
    pixel the warp samples gives the warp the same picture to sample.
    """
    if quad is None:
        return None
    try:
        q = np.asarray(quad, dtype=np.float64).reshape(4, 2)
        w, h = int(sensor_wh[0]), int(sensor_wh[1])
    except (TypeError, ValueError):
        return None
    if w <= 0 or h <= 0 or not np.all(np.isfinite(q)):
        return None
    xs, ys = q[:, 0], q[:, 1]
    if xs.max() - xs.min() < 2 or ys.max() - ys.min() < 2:
        return None
    if xs.max() < 0 or ys.max() < 0 or xs.min() > w - 1 or ys.min() > h - 1:
        return None
    align = max(1, int(align))
    x0 = int(np.floor((xs.min() - margin) / align)) * align
    y0 = int(np.floor((ys.min() - margin) / align)) * align
    x1 = int(np.ceil((xs.max() + 1 + margin) / align)) * align
    y1 = int(np.ceil((ys.max() + 1 + margin) / align)) * align
    x0, y0, x1, y1 = max(0, x0), max(0, y0), min(w, x1), min(h, y1)
    if x1 - x0 < 2 or y1 - y0 < 2:
        return None
    if (x0, y0, x1, y1) == (0, 0, w, h):
        return None
    return (x0, y0, x1, y1)


def order_quad(pts):
    """Order corners as top-left, top-right, bottom-right, bottom-left."""
    s = pts.sum(axis=1)
    d = np.diff(pts, axis=1).ravel()
    return np.array([pts[np.argmin(s)], pts[np.argmin(d)],
                     pts[np.argmax(s)], pts[np.argmax(d)]], dtype=np.float32)


def warp(frame, quad, height=CARD_HEIGHT):
    """Flatten the off-axis screen into a straight-on image of a fixed height."""
    quad = np.asarray(quad, dtype=np.float32)
    wa = np.linalg.norm(quad[1] - quad[0])
    wb = np.linalg.norm(quad[2] - quad[3])
    ha = np.linalg.norm(quad[3] - quad[0])
    hb = np.linalg.norm(quad[2] - quad[1])
    aspect = max(wa, wb) / max(max(ha, hb), 1.0)

    h = int(height)
    w = max(16, int(round(h * aspect)))
    dst = np.array([[0, 0], [w - 1, 0], [w - 1, h - 1], [0, h - 1]], dtype=np.float32)
    return cv2.warpPerspective(frame, cv2.getPerspectiveTransform(quad, dst), (w, h))


def clamp_box(box):
    """A fractional (x, y, w, h) box with every edge inside [0, 1]: the box as
    it was when it already is (the same floats, so crop() cuts the same
    pixels it always cut), else each edge past the image moved to it, an edge
    that is not a number to the image's own, and a box wholly outside one of
    no width or height at that edge (crop() still hands back one pixel).

    EVERY CROP HANDED TO THE READER PASSES THROUGH HERE, by crop() — the drawn
    box, a raised box (RAISE_STEPS), the remembered rescue crop, the card the
    finder found, the flattened second read — and the remembered and raised
    boxes are clamped where they are made as well, so what the log and
    reader.json say was read is the box that was read. The 7 Nov 2026 rig log
    had leptonica's "Error in boxClipToRectangle: box outside rectangle" and
    "Error in pixScanForForeground: invalid box" over and over, and a box past
    the image is the first thing those words suggest. It was not this: crop()
    has clamped by pixel since it was written, and the reader is handed whole
    images (no SetRectangle). Measured on rendered cards, the two lines come
    from tesseract's own page layout under RECOVER_CONFIG (psm 4: its image
    finder clips a box it worked out itself) on a crop whose content is cut
    at its edge — 18 of 450 psm 4 reads of screens warped through quads past
    the frame, none of the 450 psm 6 reads of the same crops — and the read
    goes on and returns its text. See
    AUDITS.md. This makes the clamp a named rule, with an edge that is not a
    number answered too, rather than an accident of int() and max()."""
    try:
        x, y, w, h = (float(v) for v in box)
    except (TypeError, ValueError):
        return [0.0, 0.0, 1.0, 1.0]
    def axis(a, n):
        # One axis at a time, and as it was when it is already inside: the
        # same floats, so crop() cuts the pixels it always cut.
        if math.isfinite(a) and math.isfinite(n) and n >= 0 and 0.0 <= a and a + n <= 1.0:
            return a, n
        lo = min(1.0, max(0.0, a)) if math.isfinite(a) else 0.0
        hi = min(1.0, max(0.0, a + n)) if math.isfinite(a + n) else 1.0
        return lo, max(lo, hi) - lo
    x, w = axis(x, w)
    y, h = axis(y, h)
    return [x, y, w, h]


def crop(image, roi):
    """Crop to a fractional (x, y, w, h) box, clamped to the image
    (clamp_box, then by pixel: at least one pixel either way)."""
    if not roi:
        return image
    roi = clamp_box(roi)
    h, w = image.shape[:2]
    x0 = max(0, min(w - 1, int(roi[0] * w)))
    y0 = max(0, min(h - 1, int(roi[1] * h)))
    x1 = max(x0 + 1, min(w, int((roi[0] + roi[2]) * w)))
    y1 = max(y0 + 1, min(h, int((roi[1] + roi[3]) * h)))
    return image[y0:y1, x0:x1]


def to_grey(card):
    return cv2.cvtColor(card, cv2.COLOR_BGR2GRAY) if card.ndim == 3 else card


# How far from the halfway point the background has to sit before a *change* of
# mind is allowed, as a share of the card's own range. Below this it is too
# close to call and the previous answer stands.
#
# Only reached by a picture that is genuinely half one thing and half the other,
# which an offer card is not: measured over 60 noisy frames each, all four cards
# in the corpus decided the same way every single time, dark and light. A
# contrived half-and-half image flipped 16 times in 60 — and a flip is not a
# small error, because the frames either side of one are compared. Two frames of
# the same still picture judged opposite ways score 200.7 on banding_score
# against 0.7 for two judged alike, where 4.0 already means "rippling". Exposure
# is chosen by ranking candidates on exactly that number, so one flip inside a
# candidate's three frames makes the right exposure look like the worst on offer
# and writes a different one to config.json for the rest of the shift.
POLARITY_MARGIN = 0.06


def _order_level(cdf, k):
    """The k-th smallest pixel (0-based), off a cumulative histogram."""
    return int(np.searchsorted(cdf, k, side='right'))


def _lerp(a, b, t):
    """np.percentile's own linear interpolation, written out: from the lower
    neighbour below halfway and from the upper one above it, as numpy does,
    so the figure is numpy's to the last bit and not merely close to it."""
    d = float(b - a)
    return float(b) - d * (1.0 - t) if t >= 0.5 else float(a) + d * t


def _order_levels(gray):
    """(5th percentile, 95th percentile, median) of a greyscale picture —
    np.percentile(gray, (5, 95)) and np.median(gray), from one histogram.

    THE SAME THREE FIGURES, A TENTH OF THE TIME. is_dark_mode asks them of
    every crop a read hands the reader — about 900x1000 pixels — and numpy
    finds them by partitioning the whole picture twice. Profiled per stage
    on the development box (x86) over rendered Uber, DoorDash and planner
    reads, 6 frames each: 10-15ms a read, the largest thing in a read after
    tesseract itself (warp 3-4ms, the upscale 3-4ms, CLAHE 1.5ms) and about
    a tenth of a whole 93-141ms read. A picture of 8-bit pixels has 256
    levels, so a histogram is the whole sorted order: counted once (about a
    millisecond), each order statistic is a search of 256 bins.

    Not an approximation, and not sampled the way bright_end is: the
    polarity it feeds decides whether the card is inverted, and inverting a
    light card destroys the reading (is_dark_mode's note). Each figure is
    the same order statistics numpy takes, interpolated by numpy's own rule
    (_lerp) at numpy's own index, (n - 1) * q. Checked against np.percentile
    and np.median themselves over 3,147 pictures — 3,000 random ones of
    every shape from 1x1 to 400x400 (uniform, normal, two-level, banded)
    and 147 crops the reader was handed off rendered screens in both themes
    and seven degradations — identical to the bit on every one, and so is
    every polarity decided off them.
    """
    flat = np.asarray(gray, dtype=np.uint8).ravel()
    n = flat.size
    cdf = np.cumsum(np.bincount(flat, minlength=256))
    out = []
    for q in (0.05, 0.95):
        idx = (n - 1) * q
        below = int(np.floor(idx))
        above = min(below + 1, n - 1)
        a, b = _order_level(cdf, below), _order_level(cdf, above)
        out.append(_lerp(a, b, idx - below))
    mid = n // 2
    if n % 2:
        median = float(_order_level(cdf, mid))
    else:
        median = (float(_order_level(cdf, mid - 1)) + float(_order_level(cdf, mid))) / 2.0
    return out[0], out[1], median


def is_dark_mode(gray, was=None):
    """True when this card is light text on a dark ground.

    Decided from the picture rather than from a setting, because the phone's own
    theme can follow the time of day and nobody is going to tell the rig.

    The card is mostly background, so the median IS the background — and the
    question is which end of the card's own range that background sits at. Doing
    it that way rather than against a fixed level is what makes it survive the
    camera: an absolute `median < 128` gets a badly underexposed *light* card
    wrong, and inverting a light card does not degrade the reading, it destroys
    it. Measured over twelve renderings — both themes, windscreen glare, gain
    pushed, exposure starved, half-cards — the relative test got 12 of 12 and
    `median < 128` got 11.

    `was` is the last answer, when there is one. Given it, a picture too close to
    call keeps that answer rather than changing its mind on sensor noise.
    """
    # np.percentile(gray, (5, 95)) and np.median(gray), from one histogram:
    # the same figures for a tenth of the time (see _order_levels).
    lo, hi, background = _order_levels(gray)
    middle = (float(lo) + float(hi)) / 2.0
    if was is not None and abs(background - middle) < POLARITY_MARGIN * max(1.0, float(hi - lo)):
        return was
    return background < middle


# How wide a dark mark has to be before even_light takes it for the light
# falling on the card rather than ink on it, in pixels of a crop fitted to
# OCR_CARD_HEIGHT: a closing this wide removes every stroke of the payout's
# type (the widest, a bold "$" or "4" of the 900px-high crop, is well under it)
# and keeps the shade, which runs across the whole card. 41 and 81 measured
# alike on the stops card in shadow (18 of 18 frames each); 41 is the cheaper.
EVEN_LIGHT_SPAN = 41


def even_light(gray):
    """The card's own background divided out of it: dark ink on a ground
    that is the same white however the light falls across it.

    For a second read of a crop the card finder FOUND whose first read gave
    no payout (Scanner._found_card), and nothing else. rpi/testcards.py's
    DoorDash stops card under `shadow` — the left of the screen in the
    pillar's shade, down to a quarter of its light — read no payout on 12 of
    the 90 frames of the stops sweep (both light drawings, three widths, both
    boxes): the finder found the card every time (b309e12), and the found
    crop's read gave the journey and no "$14.10", which sits in the deepest of
    the shade where CLAHE's 8x8 tiles stretch the ramp and the ink together.
    A morphological closing (dilate, then erode, EVEN_LIGHT_SPAN wide) is the
    ground with the ink lifted out of it; the crop over it is the ink alone.

    Measured (development box, x86): the 90-frame sweep 78 right / 12 none ->
    90 / 0, none wrong. Over the 1,076 rendered frames (rpi/README.md, A card
    in the pillar's shadow) 17 more payouts read — those 12, a stacked stops
    card in shadow, three Early-look cards and a two-order card in daylight —
    and no frame that read a payout or a journey before reads a different one;
    none wrong. 2.3ms a call on a 900x992 crop; the read it adds is the cost,
    ~100ms on a frame whose found read lost its payout (those 17: 132 -> 238ms
    median), and nothing on any other.

    A second chance, not a second opinion, and measured so: evening out EVERY
    found read instead turned two right $21.35s into $21.38 (the two-customer
    stops card under blur) for 31 more payouts — a wrong figure added, so not
    done. Not on the drawn box's read either: it is the read every card gets,
    and nothing measured asks it there. A Gaussian background (sigma 40) and
    per-column 90th percentiles read the same 18 shadow frames too, at 71ms
    and 17ms a crop for the evening out and preprocess() together, against 9ms
    for this; CLAHE with a clip of 4 instead of 2.5 read none of the 12.
    """
    bg = cv2.morphologyEx(gray, cv2.MORPH_CLOSE, cv2.getStructuringElement(
        cv2.MORPH_RECT, (EVEN_LIGHT_SPAN, EVEN_LIGHT_SPAN)))
    return cv2.divide(gray, np.maximum(bg, 1), scale=255)


def preprocess(card, dark=None, flatten=False):
    """Grey, put the ink dark side up, even out the glare, stretch contrast.

    CLAHE rather than a global stretch because a windshield puts a bright band
    across part of the screen and leaves the rest dim.

    The inversion is what makes a dark-mode card readable at all. Tesseract is
    run with tessedit_do_invert=0 — see OCR_CONFIG — which switches off its own
    white-on-black retry, and that was a sound trade for as long as this handed
    it dark text on a light card every single time. A phone in dark mode breaks
    that premise silently: measured on a rendered card the reader returned
    'Ee y Piece ek te | So | - - ee ee ne ee oo' and the offer was simply never
    seen. Letting tesseract do the flip instead costs a whole second pass over
    every dark page (255ms against 359ms measured); deciding it here costs a
    median and two percentiles, and leaves the light path exactly as it was.

    `dark` settles the question for callers that compare one prepared card with
    another — the health line's banding number, and calibration's choice of
    exposure. Both of those subtract consecutive frames, so both need every
    frame in a batch turned the same way up whatever each one would have decided
    on its own.

    `flatten` divides the card's own background out first (even_light), with
    the ink already dark side up: for a crop the card finder found.
    """
    gray = to_grey(card)
    if dark is None:
        dark = is_dark_mode(gray)
    if dark:
        gray = cv2.bitwise_not(gray)
    if flatten:
        gray = even_light(gray)
    return cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(gray)


# Ceiling on the image handed to the reader, for pictures that are outsized in
# both directions — a wide quad warped too tall. Height alone does not bound
# pixels, and an image nobody asked for is work nobody wanted.
#
# How much it is worth is smaller than it looks, and worth writing down so the
# next person does not spend the read budget here. "Tesseract's cost is linear
# in pixels" is folklore; measured on a real card it is nothing like linear —
# 1.83MP against 0.76MP is 2.4 times the pixels for 26% more time, because the
# cost is the recogniser walking the text rather than the image. (It said "four
# times" here and in the module docstring for a while, which is the same two
# measured megapixel figures with the arithmetic done wrong — and that
# multiplier is what the whole paragraph rests on.) Trimming to
# this budget also scales text down, and a card trimmed from 900px to 650px
# still read correctly, so neither side of the trade is large. It stays because
# an image nobody asked for is work nobody wanted, not because it is a lever.
MAX_OCR_PIXELS = 1_000_000


def fit_for_ocr(card, height=OCR_CARD_HEIGHT, max_pixels=MAX_OCR_PIXELS):
    """Scale a card to the size tesseract reads best, within a pixel budget."""
    if height and card.shape[0] < height:
        card = resize_height(card, height)
    pixels = card.shape[0] * card.shape[1]
    if max_pixels and pixels > max_pixels:
        card = resize_height(card, int(card.shape[0] * (max_pixels / float(pixels)) ** 0.5))
    return card


def write_jpeg(path, image, quality=80):
    """Write an image where a web server may be reading it at any moment.

    Encoded to bytes first, then renamed into place. Writing straight to a
    temporary name does not work: OpenCV chooses its encoder from the file
    extension, so a ".tmp" suffix has no writer at all. Encoding by format and
    renaming plain bytes keeps the swap atomic — half a JPEG is worse than a
    slightly old one.

    Returns None on success or the error text, because this runs on a timer and
    a caller that cannot show the picture should say so rather than die.
    """
    try:
        ok, buf = cv2.imencode('.jpg', image, [int(cv2.IMWRITE_JPEG_QUALITY), int(quality)])
        if not ok:
            return 'jpeg encoding failed'
        tmp = path + '.part'
        with open(tmp, 'wb') as fh:
            fh.write(buf.tobytes())
        os.replace(tmp, path)
        return None
    except Exception as e:
        return str(e)


def resize_height(image, height):
    """Resize to an exact height, either direction, keeping the aspect."""
    height = int(height)
    if height <= 0 or image.shape[0] == height:
        return image
    scale = height / float(image.shape[0])
    return cv2.resize(image, (max(1, int(round(image.shape[1] * scale))), height),
                      interpolation=cv2.INTER_CUBIC if scale > 1 else cv2.INTER_AREA)


def screen_view(frame, quad, height):
    """The phone's screen, flattened, filling the picture.

    `snapshot` below answers "is it looking at the right thing?" and is built
    for that: the whole scene, shrunk hard, with the corners drawn on. That is
    the right picture for aiming a camera and the wrong one for *reading* the
    phone through it, which is what the rig's own display is used for when the
    driver is working the phone with a bluetooth mouse rather than a thumb.
    Most of a scene view is car interior, and the part that is not is a couple
    of hundred pixels of phone.

    This is the same warp the reader uses — straight on, at a fixed height —
    without the OCR preprocessing, which is contrast-stretched, thresholded and
    sometimes inverted, and is a picture of a page rather than a picture of a
    screen. Colour where the frame has colour, because "which button is blue"
    is a thing a person reads off a phone and a reader never does.

    Not cropped to the reading box either. The box is deliberately the part of
    the screen a *price* lives in; the Accept button is outside it on every card
    shape here, and a view you cannot see the button in is not one you can drive
    the phone from.

    Returns None when there is nothing to flatten, so the caller can fall back
    to the scene rather than publish a stretched picture of the wrong corners.
    """
    if quad is None or height <= 0:
        return None
    quad = np.asarray(quad, dtype=np.float32)
    if quad.shape != (4, 2) or not np.all(np.isfinite(quad)):
        return None
    h, w = frame.shape[:2]
    # Corners that have wandered off the frame warp to a picture of the black
    # outside it. The tracker can produce those between a phone being moved and
    # the recovery noticing, and they are exactly when somebody is looking.
    if quad[:, 0].max() < 0 or quad[:, 1].max() < 0:
        return None
    if quad[:, 0].min() > w or quad[:, 1].min() > h:
        return None
    view = warp(frame, quad, height)
    if view.ndim == 2:
        view = cv2.cvtColor(view, cv2.COLOR_GRAY2BGR)
    return view


# The colour a card FOUND above the drawn card box is outlined in on the live
# view, BGR: amber, against the screen's green. See outline_found.
AMBER = (0, 176, 255)


def outline_found(view, quad, box, colour=AMBER, thickness=2):
    """Draw a box given as fractions of `quad` onto `view`, in place.

    The card the last read was taken through, when the finder found it above
    the drawn card box (Scanner._look) — so the driver can see on the live view
    that the payout on the panel came off a card the rig went looking for, and
    which one. `quad` is the screen's corners in the view's own pixels; the box
    goes through the same perspective as the screen, so it sits on the card in
    the scene view as well as on the flattened phone view.
    """
    if view is None or quad is None or not box:
        return view
    q = np.asarray(quad, dtype=np.float32).reshape(4, 2)
    unit = np.array([[0, 0], [1, 0], [1, 1], [0, 1]], dtype=np.float32)
    m = cv2.getPerspectiveTransform(unit, q)
    x, y, w, h = [float(v) for v in box]
    pts = np.array([[[x, y]], [[x + w, y]], [[x + w, y + h]], [[x, y + h]]], dtype=np.float32)
    drawn = cv2.perspectiveTransform(pts, m).reshape(-1, 2)
    cv2.polylines(view, [np.round(drawn).astype(np.int32)], True, colour, thickness)
    return view


def snapshot(frame, quad, roi, card_height=CARD_HEIGHT, width=640, card=None,
             warp_card=True, found=None):
    """One image that answers "is it looking at the right thing?".

    The whole frame with the calibrated corners drawn on it, and inset, the
    exact card image handed to the OCR engine. Aim problems show up in the
    first; focus and glare problems show up in the second.

    This runs several times a second on a small computer that is also trying to
    read, so it does the least it can: it shrinks first and draws on the small
    picture, rather than copying and drawing over a 12MB frame to throw 97% of
    it away, and it will take a card image the reader has already made rather
    than warping a second one. Pass `card` whenever a read just produced one —
    the picture is more honest that way as well, since it is then literally
    what the reader saw and not a re-creation of it.
    """
    scale = width / float(frame.shape[1])
    # resize returns a new array, so this is also the copy. Linear rather than
    # area: over a 4-megapixel frame that is the difference between 6ms and
    # 0.4ms, which at several frames a second is most of what the preview
    # costs, and the aliasing it trades away lands on a 640px thumbnail of a
    # car interior. The one part of this picture anybody reads detail from is
    # the inset, which is the reader's own image and is not resampled here.
    view = cv2.resize(frame, (width, max(1, int(frame.shape[0] * scale))),
                      interpolation=cv2.INTER_LINEAR)
    if quad is not None:
        q = (np.asarray(quad, dtype=np.float32) * scale).astype(np.int32)
        cv2.polylines(view, [q], True, (100, 201, 23), 2)
        # ...and the card the last read was taken through, when it was one the
        # finder found above the drawn box. See outline_found.
        if found:
            outline_found(view, np.asarray(quad, dtype=np.float32) * scale, found)

    if quad is not None:
        if card is None:
            # `warp_card` is False when the frame handed here is the preview
            # stream rather than the sensor. Warping that would produce an inset
            # at a fraction of the reader's resolution, and the inset is the one
            # part of this picture a person reads detail from — a soft one looks
            # exactly like a focus problem, so the honest thing is no inset at
            # all until a real read has made one.
            if not warp_card:
                return view
            card = preprocess(crop(warp(frame, quad, card_height), roi))
        if card.ndim == 2:
            card = cv2.cvtColor(card, cv2.COLOR_GRAY2BGR)
        # Inset it at a third of the width, bottom-right, inside a border so it
        # reads as a separate picture rather than part of the scene.
        cw = width // 3
        ch = max(1, int(card.shape[0] * (cw / float(card.shape[1]))))
        ch = min(ch, view.shape[0] - 20)
        cw = max(1, int(card.shape[1] * (ch / float(card.shape[0]))))
        card = cv2.resize(card, (cw, ch), interpolation=cv2.INTER_AREA)
        x0, y0 = view.shape[1] - cw - 8, view.shape[0] - ch - 8
        if x0 > 0 and y0 > 0:
            view[y0:y0 + ch, x0:x0 + cw] = card
            cv2.rectangle(view, (x0 - 2, y0 - 2), (x0 + cw + 1, y0 + ch + 1), (255, 255, 255), 2)
    return view


# A RAM-backed file handed to tesseract instead of the image itself.
#
# pytesseract's array path routes the picture through PIL, whose PNG encoder
# measured 93ms — well over a third of a whole read, spent compressing an image
# that tesseract is about to decompress again. An uncompressed PGM of the same
# picture encodes in 0.1ms and tesseract reads it just as happily: 262ms a read
# becomes 157ms, for no change in what comes back.
#
# /dev/shm when it exists, so this never touches the SD card. One file per
# reading *thread*, reused.
#
# Per thread rather than per process because two reads of the same card can now
# run at once (Scanner.read_many). A single shared path would have had them
# overwriting each other's image between the write and tesseract opening it —
# a race that produces a plausible reading of the wrong frame, which is the
# worst failure this code has.
_SCRATCH = {}
_SCRATCH_LOCK = threading.Lock()


def _clear_scratch():
    """/dev/shm is RAM. Leaving a megabyte of it behind per run is rude."""
    for path in list(_SCRATCH.values()):
        try:
            os.remove(path)
        except OSError:
            pass


def stage_for_ocr(image):
    """Put an image where tesseract can read it cheaply. Returns a path.

    Falls back to handing over the array — slow but correct — if the scratch
    file cannot be written, since a working slow read beats a broken fast one.
    """
    key = threading.get_ident()
    path = _SCRATCH.get(key)
    if path is None:
        base = '/dev/shm' if os.path.isdir('/dev/shm') and os.access('/dev/shm', os.W_OK) \
            else tempfile.gettempdir()
        path = os.path.join(base, 'uberscan-ocr-%d-%d.pgm' % (os.getpid(), key))
        with _SCRATCH_LOCK:
            if not _SCRATCH:
                atexit.register(_clear_scratch)
            _SCRATCH[key] = path
    # PGM is greyscale only, which everything here already is by this point.
    if image.ndim == 3:
        image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
    try:
        if cv2.imwrite(path, image):
            return path
    except Exception:
        pass
    return image


# --- the engine, kept alive ------------------------------------------------
#
# Every read used to spawn a `tesseract` process, and a fresh process re-loads
# and unpacks the LSTM model before it looks at a single pixel. Measured here:
# 81.8ms of a 129.1ms read, or **63% of it**, spent starting up — and paid again
# on every one of the four (median) to fourteen (worst) reads that get merged
# into one stored offer. The module note at the top of this file says the wins
# are in not running tesseract rather than in shaving pixels off a picture it
# was going to read anyway. True, and it missed that most of each run was not
# reading anything.
#
# So the engine is initialised once and kept. Same library the binary is a
# wrapper around — libtesseract.so.5 is already on the box as its dependency, so
# nothing new is installed — same traineddata, same OEM, same variables, and the
# TSV it returns is byte-identical to the binary's, header line aside. Measured
# on the same card: **124.8ms to 37.2ms**.
#
# One engine per thread, because look_many runs two reads at once and a
# TessBaseAPI is not shareable. Each holds its own copy of the model, which is
# the cost of this: memory for time.
#
# Everything here is allowed to fail. A missing library, a missing symbol, an
# init that returns non-zero, an exception mid-read — any of them and this hands
# the read back to the binary, permanently, and says so once. A rig that reads
# slowly is working; a rig that does not read is not. `UBERSCAN_TESSERACT=binary`
# is the way back without a code change, in the same spirit as --no-thread.
#
# GetTSVText is reached by its C++ symbol because the C wrapper does not export
# it. That is the one brittle thing in here, so it is looked up at init and its
# absence is simply another reason to use the binary.
_TSV_SYMBOL = '_ZN9tesseract11TessBaseAPI10GetTSVTextEi'

_TESS_LIB = None                 # None: not tried. False: not usable.
_TESS_LOCK = threading.Lock()
_TESS_LOCAL = threading.local()
_TESS_OPEN = []                  # every engine built, so they can be closed
_TESS_SAID = False


def _tess_off(why):
    """Give up on the library, once, out loud."""
    global _TESS_LIB, _TESS_SAID
    _TESS_LIB = False
    if not _TESS_SAID:
        _TESS_SAID = True
        print('reading with the tesseract binary instead of the library: %s' % why)


def _tess_lib():
    """The shared library, bound, or False."""
    global _TESS_LIB
    if _TESS_LIB is not None:
        return _TESS_LIB
    with _TESS_LOCK:
        if _TESS_LIB is not None:
            return _TESS_LIB
        if os.environ.get('UBERSCAN_TESSERACT', '').lower() == 'binary':
            _tess_off('asked for by UBERSCAN_TESSERACT')
            return False
        try:
            lib = ctypes.CDLL('libtesseract.so.5')
            lib.TessBaseAPICreate.restype = ctypes.c_void_p
            lib.TessBaseAPIInit2.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                             ctypes.c_char_p, ctypes.c_int]
            lib.TessBaseAPIInit2.restype = ctypes.c_int
            lib.TessBaseAPISetVariable.argtypes = [ctypes.c_void_p, ctypes.c_char_p,
                                                   ctypes.c_char_p]
            lib.TessBaseAPISetVariable.restype = ctypes.c_bool
            lib.TessBaseAPISetPageSegMode.argtypes = [ctypes.c_void_p, ctypes.c_int]
            lib.TessBaseAPISetImage.argtypes = [ctypes.c_void_p, ctypes.c_void_p,
                                                ctypes.c_int, ctypes.c_int,
                                                ctypes.c_int, ctypes.c_int]
            lib.TessBaseAPIGetUTF8Text.argtypes = [ctypes.c_void_p]
            lib.TessBaseAPIGetUTF8Text.restype = ctypes.c_void_p
            lib.TessBaseAPIEnd.argtypes = [ctypes.c_void_p]
            lib.TessBaseAPIDelete.argtypes = [ctypes.c_void_p]
            lib.TessDeleteText.argtypes = [ctypes.c_void_p]
            tsv = getattr(lib, _TSV_SYMBOL)
            tsv.argtypes = [ctypes.c_void_p, ctypes.c_int]
            tsv.restype = ctypes.c_void_p
            lib.uberscan_tsv = tsv
            _TESS_LIB = lib
        except Exception as e:
            _tess_off(str(e))
    return _TESS_LIB


def _tess_config(config):
    """(oem, psm, variables) out of a tesseract command line, or None.

    None means "not a command line this understands", and the caller falls back
    to the binary rather than guessing at it. Every flag has to be recognised:
    silently dropping one would read the card under settings nobody asked for,
    which is the sort of difference that shows up as a wrong number.
    """
    oem, psm, variables = 3, 3, []
    parts = shlex.split(config or '')
    i = 0
    while i < len(parts):
        flag = parts[i]
        nxt = parts[i + 1] if i + 1 < len(parts) else None
        try:
            if flag == '--oem' and nxt is not None:
                oem = int(nxt)
            elif flag == '--psm' and nxt is not None:
                psm = int(nxt)
            elif flag == '-c' and nxt is not None and '=' in nxt:
                key, value = nxt.split('=', 1)
                variables.append((key, value))
            else:
                return None
        except ValueError:
            return None
        i += 2
    return oem, psm, tuple(variables)


class _Tesseract:
    """One initialised engine, on one thread."""

    def __init__(self, lib, oem, variables):
        self.lib = lib
        self.api = ctypes.c_void_p(lib.TessBaseAPICreate())
        if not self.api:
            raise RuntimeError('tesseract would not start')
        if lib.TessBaseAPIInit2(self.api, None, b'eng', int(oem)) != 0:
            lib.TessBaseAPIDelete(self.api)
            self.api = None
            raise RuntimeError('tesseract would not load eng')
        # Tesseract narrates to stderr — "Estimating resolution as 146" on every
        # read, and more when a page confuses it. Run as a subprocess that went
        # to a pipe pytesseract threw away; run in this process it goes to the
        # rig's own log, several lines a second while a card is up, in the file
        # a driver pastes back. Sending it to the same place the binary's copy
        # went is not losing anything. Set before the caller's own variables, so
        # a caller that wants it back can ask.
        lib.TessBaseAPISetVariable(self.api, b'debug_file', b'/dev/null')
        for key, value in variables:
            lib.TessBaseAPISetVariable(self.api, key.encode(), str(value).encode())
        _TESS_OPEN.append(self)

    # True while a read is inside the engine. See _close_engines.
    reading = False

    def read(self, image, psm, tsv):
        # Greyscale and contiguous, which is what SetImage is being told it is.
        # A picture that is neither would be read as noise rather than refused.
        if image.ndim == 3:
            image = cv2.cvtColor(image, cv2.COLOR_BGR2GRAY)
        buf = np.ascontiguousarray(image, dtype=np.uint8)
        height, width = buf.shape[:2]
        self.reading = True
        try:
            self.lib.TessBaseAPISetPageSegMode(self.api, int(psm))
            self.lib.TessBaseAPISetImage(self.api, buf.ctypes.data,
                                         width, height, 1, width)
            got = (self.lib.uberscan_tsv(self.api, 0) if tsv
                   else self.lib.TessBaseAPIGetUTF8Text(self.api))
            if not got:
                return ''
            try:
                return ctypes.string_at(got).decode('utf-8', 'replace')
            finally:
                self.lib.TessDeleteText(ctypes.c_void_p(got))
        finally:
            self.reading = False

    def close(self):
        if self.api:
            # Ended as well as deleted: without it tesseract prints a wall of
            # "LEAK! object still has count 1" at exit, which is the last thing
            # in the log a driver would paste back.
            self.lib.TessBaseAPIEnd(self.api)
            self.lib.TessBaseAPIDelete(self.api)
            self.api = None


# Two, because a paired read is two frames and OMP_THREAD_LIMIT pins each engine
# to one core — two at once on a four-core Pi leaves the camera loop the other
# two. A larger batch is not refused, it queues, which is the right answer
# rather than a wider fan-out onto cores that are already busy.
_READ_WORKERS = 2
_READ_POOL = None
_READ_POOL_LOCK = threading.Lock()


class _DaemonPool(object):
    """A fixed pair of DAEMON threads with ThreadPoolExecutor.map's answer.

    It was a ThreadPoolExecutor, whose workers are not daemons: the interpreter
    joins them on the way out, so a read hung inside the engine kept the
    process alive after the loop had stopped and Reader.close had given up on
    it (3 s) — the scanner did not exit, and only the supervisor's SIGKILL
    ended it. Measured with a read held 30 s: the process left at 30.4 s, and a
    read that never returns holds it for ever. A daemon thread is not waited
    for (rpi/test_pipeline.py, "a hung paired read does not delay exit").

    The same two threads for the life of the process, as before, because the
    engine belongs to the thread (see _in_process); and the answer in frame
    order, raising the first frame's exception in that order, as map() did.
    """

    def __init__(self, workers, name):
        self._jobs = queue.Queue()
        for i in range(workers):
            threading.Thread(target=self._serve, name='%s_%d' % (name, i),
                             daemon=True).start()

    def _serve(self):
        while True:
            done, fn, arg = self._jobs.get()
            try:
                done.set_result(fn(arg))
            except BaseException as e:            # noqa: BLE001 — handed back
                done.set_exception(e)

    def map(self, fn, items):
        pending = []
        for item in items:
            done = futures.Future()
            self._jobs.put((done, fn, item))
            pending.append(done)
        return [done.result() for done in pending]


def _read_pool():
    global _READ_POOL
    if _READ_POOL is None:
        with _READ_POOL_LOCK:
            if _READ_POOL is None:
                _READ_POOL = _DaemonPool(_READ_WORKERS, 'ocr')
    return _READ_POOL


# THE RESCUE'S NEXT READ, STARTED ON A SPARE CORE BEFORE IT IS KNOWN TO BE WANTED.
#
# A read through a drawn card box that loses the payout is rescued in a
# chain, one read after another: the box's read (and its second look), then
# the card finder and its read of the card it found, then the box raised
# 0.09 and, when that finds no payout, 0.18 (Scanner._look). The owner's rig
# measured what that costs on its health lines: +3.5 to +4.6 s on top of a
# 1.7-2.4 s read, every second of it after the box's read waiting on the
# read before. And on 3 Nov, banding 28.5, two raised reads in a row found
# nothing — four seconds spent, one after the other.
#
# Each link reads a crop that does not depend on the read before it: the
# finder looks at the screen, not at the box's text, and the raised boxes
# are fixed steps above the drawn one. Only the DECISION of which to take
# does. So the next link is started on a spare core while this one is read,
# and when the chain reaches it the answer is already there, or nearly:
#
#   - the finder and its read of the card it found, beside the box's read
#     (Scanner._finder_ahead), whenever the box is a drawn one with room
#     above it — the only reads the finder can ever be asked on;
#   - the box raised 0.18, beside the read raised 0.09.
#
# THE ANSWER IS THE ONE THE CHAIN GAVE, NOT A FASTER APPROXIMATION OF IT. The
# chain decides exactly as before, in the same order, on the same rules
# (worth_a_second_look, rescue_refused, raise_journey and the rest are not
# touched); a link started ahead is the same function on the same crop with
# the same polarity, and is used only where the chain would have read it
# itself — otherwise it is dropped. Tesseract's LSTM is deterministic per
# image, and every engine is the same model (_Tesseract). Measured against
# the reader as it stood (86eb82a) over every rendered set this repo draws —
# see rpi/README.md, under "The rescue's next read is started early" —
# every frame gave the same figures, crop, text and rescue.
#
# Two threads, because a read is two frames at once (_READ_WORKERS): with
# one, the frame that got it finished early and the paired read still
# waited on the frame that did not — a stops card's paired read measured
# 407ms median before and 400 with one, 259 with two (x86, beside the
# stand-in camera loop below). An answer asked for before its thread has
# begun on it is taken back and read in place (_taken), and a job is only
# offered to an idle thread (_SparePool.offer), so a busy spare never makes
# the chain wait longer than it would have.
#
# NICED, because the cores were never the camera loop's to give. Two frames
# each with a link ahead is four tesseracts on a four-core Pi, and the loop
# that holds the camera — capture, the gate, the tracker, the live view — is
# the fifth thing wanting a core. At the kernel's niceness 10 these threads
# get about a tenth of a core's share against anything at 0, so they run on
# what the loop and the paired read leave idle and give it back the moment
# either wants it. Measured on the development box (4 cores, like the Pi)
# with a stand-in loop on its own thread — every 33ms, a sensor frame shrunk
# to the gate's thumbnail and a 640x480 JPEG encoded, ~15ms of work a tick
# — through 24 paired first reads of DoorDash stops cards: the loop's tick
# took 15.4ms median, 20.7 p95 with no spare threads; 14.8 / 19.4 with two
# niced; 15.2 / 27.4 with two at the loop's own priority. Not a frame late
# in any of them. The paired read: 407ms median before, 259 after (-36%).
#
# A rig too hot, or throttling, has them switched off (spare_cores, from
# scan_pi's heat guard): a link ahead is work that may be thrown away, and
# work thrown away on a Pi the firmware is already slowing is heat for
# nothing. So is a rig started --no-parallel, which asked for one read at a
# time.
_SPARE_WORKERS = 2
_SPARE_NICE = 10
_SPARE_POOL = None
_SPARE_ON = True


def spare_cores(on):
    """Allow or forbid starting the rescue's next read early (see above).
    Returns whether it changed."""
    global _SPARE_ON
    was, _SPARE_ON = _SPARE_ON, bool(on)
    return was != _SPARE_ON


class _SparePool(object):
    """Daemon threads that take a job only when one of them is idle.

    Not _DaemonPool, whose map() queues whatever it is given: a link queued
    behind another frame's would start late, and the chain would wait on
    it longer than reading it in place. offer() says no instead, and the
    caller reads in place exactly as it always did. Daemons for _DaemonPool's
    reason (a read hung in the engine must not hold the process at exit);
    the same threads for the life of the process, because the engine
    belongs to the thread (_in_process)."""

    def __init__(self, workers, name, nice):
        self._jobs = queue.Queue()
        self._idle = workers
        self._lock = threading.Lock()
        self._nice = nice
        for i in range(workers):
            threading.Thread(target=self._serve, name='%s_%d' % (name, i),
                             daemon=True).start()

    def _serve(self):
        try:
            os.setpriority(os.PRIO_PROCESS, threading.get_native_id(), self._nice)
        except (AttributeError, OSError):
            pass
        # Every engine this thread reads with waits behind a card read for its
        # slot (OCR_SLOTS), and gives up when the chain let go of its answer.
        _SLOT_LOCAL.role = 'spare'
        while True:
            done, fn = self._jobs.get()
            try:
                if done.set_running_or_notify_cancel():
                    _SLOT_LOCAL.job = done
                    try:
                        done.set_result(fn())
                    except BaseException as e:    # noqa: BLE001 — handed back
                        done.set_exception(e)
                    finally:
                        _SLOT_LOCAL.job = None
            finally:
                with self._lock:
                    self._idle += 1

    def offer(self, fn):
        """A Future for fn() on an idle thread, or None when none is idle."""
        with self._lock:
            if self._idle <= 0:
                return None
            self._idle -= 1
        done = futures.Future()
        self._jobs.put((done, fn))
        return done


def _spare_pool():
    global _SPARE_POOL
    if _SPARE_POOL is None and _SPARE_WORKERS > 0:
        with _READ_POOL_LOCK:
            if _SPARE_POOL is None:
                _SPARE_POOL = _SparePool(_SPARE_WORKERS, 'spare', _SPARE_NICE)
    return _SPARE_POOL


def _ahead(fn):
    """fn() started on a spare core, or None (no spare idle, or none at all)."""
    if not _SPARE_ON:
        return None
    pool = _spare_pool()
    return pool.offer(fn) if pool is not None else None


def _taken(ahead, fn):
    """What fn() returns: the spare core's answer when it was started there and
    is no longer queued, else fn() here and now."""
    if ahead is not None and not ahead.cancel():
        try:
            return ahead.result()
        except Exception:                         # noqa: BLE001 — asked again
            pass
    return fn()


def _drop(ahead):
    """Let go of an answer nobody is going to ask for: taken back when it is
    still queued, and when it has begun, stopped at its next engine (the
    spare thread's next ask for a slot raises _Dropped; see OCR_SLOTS)."""
    if ahead is not None and not ahead.cancel():
        ahead.dropped = True
        _SLOTS.poke()


# ONE GATE FOR EVERY ENGINE: AT MOST OCR_SLOTS TESSERACTS READING AT ONCE, THE
# CARD'S OWN READ FIRST, THE MAP LABEL NEVER BESIDE A PAIRED READ.
#
# Every engine above was given its thread for a reason measured alone — the
# paired frame (_READ_WORKERS), the rescue's next link on a spare core
# (_SPARE_WORKERS), DoorDash's map label on its own thread (scan_pi.MapLabels)
# — and nothing counted them together. A DoorDash card's first read can be
# two frames, two links started ahead and a label asked every 2 s: five
# engines on a Pi 4's four cores, beside the camera loop that must never wait.
# tools/pi_bench.py on the owner's Pi 4 read an Uber card in 392 ms median
# with the service stopped; the 9 Nov shift's health lines, same build, said
# `read 979-1526` ms median, the process at 120-169% of a core, load 2.1-5.3.
#
# So every tesseract call (ocr, tsv_rows; the library and the binary alike)
# takes a slot first, and gives it back when the engine returns. A slot is
# given to the highest-ranked asker: a card read ('card': the reader's
# threads, the paired frame's, a ⌖ press's whole-screen read and the
# planner's, which are read by the same reader), then the rescue's links
# started ahead ('spare'), then the map label ('label'). Neither of the two
# below a card read is given a slot while one waits, and each gives it back
# after every engine call (a label's three boxes are three asks), so the
# longest a card read can wait on one is the one engine call it began while
# no card read was asking. The label besides reads only while fewer than
# LABEL_BELOW engines are reading: not while the paired read has both its
# frames in the engines. And a link the chain let go of (_drop) is stopped at
# its next slot, not read for nobody: the box's read found the payout, so the
# finder's read ahead of it was never going to be asked.
#
# WHY FOUR, NOT TWO. Two — the paired read's frames, the other two cores the
# camera loop's — was the first guess, and measured it was wrong. With
# tools/pi_bench.py --busy (the scanner's concurrent work, its real classes,
# on rendered frames: paired reads back to back, the label asked every 2 s,
# the map band, the live view at 30/s, a stand-in camera loop) on the
# development box, 4 cores like the Pi, a new DoorDash card every 2.5 s so its
# first read is the rescue: that read took 182-186 ms median with no gate,
# 190 with 4 slots, 218 with 3 and 278 with 2 (+50%) — at 2 the finder's read
# started ahead waited for the box's reads (143 ms median, 30 of 30) and the
# spare cores bought nothing. The other reads, Uber 69-71 ms and DoorDash's
# remembered crop 94-96, and the loop's tick p95 (8.4-9.6 ms), were the same
# at every setting. Four is one engine per core, the most the rig ever wants
# for a card (two frames, a link ahead of each), so it holds a card read's
# engines to the cores without ever making one wait; the gate's work is the
# ranking and the label. Pinned to 2 cores (an oversubscribed machine) every
# setting read alike, the rescue 313 ms. See rpi/README.md, under "One gate
# for every engine".
#
# WHAT IT DID NOT FIND: THE GAP. On that box the reads beside everything else
# took what they take alone (an Uber card 70-72 ms busy, 69-76 alone), with
# more than two engines reading under 5% of the time. Whatever turns 392 ms
# into 1-1.5 s on the Pi, it was not reproduced here by engines sharing
# cores; tools/pi_bench.py --busy on the Pi, and the health line's "ocr slots"
# part (its share of time at each count of engines), are what will say.
#
# NOTHING HERE DECIDES WHAT A READ SAYS. A slot changes when an engine runs,
# never what it is given or what it answers: tesseract's LSTM is deterministic
# per image and every engine is the same model (_Tesseract). The chain decides
# exactly as before; a link stopped as dropped was one whose answer the chain
# had already thrown away. Measured over every rendered set this repo draws,
# paired, through one slot and two (rpi/README.md): every frame gave the same
# figures, crop, text and rescue as cf10ded.
#
# UBERSCAN_OCR_SLOTS=0 in the environment turns the gate off — every engine
# reads when its thread asks and a dropped link reads on, exactly as before
# it — without a code change, in the spirit of UBERSCAN_TESSERACT=binary; a
# number sets the slots.
OCR_SLOTS = 4
SLOT_ROLES = ('card', 'spare', 'label')
_LABEL_RANK = SLOT_ROLES.index('label')
# The label reads only while fewer engines than this are: the paired read's
# two (_READ_WORKERS). 0 would let it take any free slot.
LABEL_BELOW = _READ_WORKERS
# How many waits per role a health window keeps (ocr_slot_waits): a shift's
# two minutes is a few hundred engine calls at most.
SLOT_WAITS_KEEP = 512


def _slots_from_env(default=OCR_SLOTS, env=None):
    """The slots asked for by UBERSCAN_OCR_SLOTS, else `default`. A value that
    is not a whole number at or above 0 is ignored, and the default kept."""
    raw = str((os.environ if env is None else env).get('UBERSCAN_OCR_SLOTS', '')).strip()
    try:
        n = int(raw)
    except ValueError:
        return default
    return n if n >= 0 else default


class _Dropped(Exception):
    """A spare link whose answer the chain let go of, stopped at its next engine."""


_SLOT_LOCAL = threading.local()


class _OcrSlots(object):
    """At most `slots` engines reading at once (0: no limit), a card read
    first, then a spare link, then a label. See OCR_SLOTS."""

    def __init__(self, slots):
        self.slots = int(slots)
        self.label_below = LABEL_BELOW
        self._cond = threading.Condition(threading.Lock())
        self._reading = 0
        self._waiting = [0] * len(SLOT_ROLES)
        # Per role: engine calls asked for, and the ms each one that had to
        # wait waited, since the health window last took them (taken()).
        self._asks = dict((r, 0) for r in SLOT_ROLES)
        self._waits = dict((r, []) for r in SLOT_ROLES)
        self.most = 0             # the most engines reading at once, ever
        # Seconds spent with k engines reading, k = 0, 1, 2...: what the
        # gate held the machine to, since the window last took it.
        self._at = time.monotonic()
        self._spent = {}
        # ...and spare links stopped at a slot because the chain let go of
        # their answer (_drop): engine calls not made for nobody.
        self._stopped = 0

    def _tick(self):
        now = time.monotonic()
        k = self._reading
        self._spent[k] = self._spent.get(k, 0.0) + (now - self._at)
        self._at = now

    def _free(self, rank):
        if self.slots <= 0:
            return True
        # The label, last, reads only while fewer than `label_below`
        # engines are (LABEL_BELOW): not beside a paired read in full flow.
        if rank == _LABEL_RANK and self.label_below and self._reading >= self.label_below:
            return False
        return self._reading < self.slots and not any(self._waiting[:rank])

    def _dropped(self):
        job = getattr(_SLOT_LOCAL, 'job', None)
        return job is not None and getattr(job, 'dropped', False)

    def take(self, role):
        """Wait for a slot; returns the ms waited. Raises _Dropped for a
        spare link whose answer was let go of."""
        rank = SLOT_ROLES.index(role)
        with self._cond:
            self._asks[role] += 1
            waited = 0.0
            # Off (0): counted, and nothing else — every engine reads when
            # its thread asks and a dropped link reads on, exactly as before
            # the gate.
            if self.slots > 0 and not self._free(rank):
                began = time.monotonic()
                self._waiting[rank] += 1
                try:
                    while not self._free(rank):
                        if self._dropped():
                            self._stopped += 1
                            raise _Dropped()
                        self._cond.wait(1.0)
                finally:
                    self._waiting[rank] -= 1
                waited = (time.monotonic() - began) * 1000.0
                kept = self._waits[role]
                kept.append(waited)
                del kept[:-SLOT_WAITS_KEEP]
            if self.slots > 0 and self._dropped():
                # Others may have been held back while this one waited.
                self._stopped += 1
                self._cond.notify_all()
                raise _Dropped()
            self._tick()
            self._reading += 1
            self.most = max(self.most, self._reading)
        _SLOT_LOCAL.waited = getattr(_SLOT_LOCAL, 'waited', 0.0) + waited
        return waited

    def give(self):
        with self._cond:
            self._tick()
            self._reading -= 1
            self._cond.notify_all()

    def poke(self):
        """Wake the waiters: a link was dropped, or the slots changed."""
        with self._cond:
            self._cond.notify_all()

    def taken(self, reset=True):
        """{role: {'asks', 'waited': [ms, ...]}, 'spent': {engines: s},
        'stopped': n} since the last reset."""
        with self._cond:
            self._tick()
            out = dict((r, {'asks': self._asks[r], 'waited': list(self._waits[r])})
                       for r in SLOT_ROLES)
            out['spent'] = dict(self._spent)
            out['stopped'] = self._stopped
            if reset:
                for r in SLOT_ROLES:
                    self._asks[r] = 0
                    self._waits[r] = []
                self._spent = {}
                self._stopped = 0
        return out


_SLOTS = _OcrSlots(_slots_from_env())


def ocr_slots(n=None):
    """Set how many engines may read at once (0: no limit); returns what it
    was. None only asks."""
    was = _SLOTS.slots
    if n is not None:
        _SLOTS.slots = max(0, int(n))
        _SLOTS.poke()
    return was


def ocr_label_below(n=None):
    """Set below how many engines reading the label may take a slot (0: any
    free slot); returns what it was. None only asks."""
    was = _SLOTS.label_below
    if n is not None:
        _SLOTS.label_below = max(0, int(n))
        _SLOTS.poke()
    return was


def ocr_slot_waits(reset=True):
    """What the gate did since this was last asked (see _OcrSlots.taken)."""
    return _SLOTS.taken(reset)


class ocr_role(object):
    """`with ocr_role('label'):` — the engine calls made inside rank as
    `role` (SLOT_ROLES) on this thread; outside, as they did."""

    def __init__(self, role):
        if role not in SLOT_ROLES:
            raise ValueError('no such OCR role: %r' % role)
        self.role = role

    def __enter__(self):
        self.was = getattr(_SLOT_LOCAL, 'role', None)
        _SLOT_LOCAL.role = self.role
        return self

    def __exit__(self, *exc):
        _SLOT_LOCAL.role = self.was
        return False


def slot_waited():
    """The ms this thread's engine calls have waited for a slot, ever: a
    read's share is the difference across it (Scanner._look)."""
    return getattr(_SLOT_LOCAL, 'waited', 0.0)


class _engine_slot(object):
    """One engine call's slot, ranked by this thread's role ('card' unless
    set: _SparePool's threads, ocr_role)."""

    def __enter__(self):
        _SLOTS.take(getattr(_SLOT_LOCAL, 'role', None) or 'card')
        return self

    def __exit__(self, *exc):
        _SLOTS.give()
        return False


# A ceiling on engines, whatever the threading above does.
#
# Each holds its own copy of the model — 11.7MB for the first, 14.2MB for the
# second — so a caller that reads from a fresh thread every time would eat the
# Pi. The pool above is the fix; this is the backstop, because the failure it
# guards against is a rig running out of memory mid-shift and the cost of being
# wrong about it is one slow read.
#
# SIX, where it was four: the two spare threads (_SPARE_WORKERS) hold an
# engine each, beside the paired read's two and the map label's one
# (scan_pi.MapLabels) — five in a running rig, and at four the fifth to ask
# would have been refused and read on the binary, a whole model load per
# read. One over, for --no-parallel's reader thread. Measured on the
# development box, the RSS each new engine added after the first (26.7MB,
# which loads the library): 9.5-14.2MB, so the two spares are ~25MB of a Pi
# 4's memory.
MAX_ENGINES = 6


def _close_engines():
    for engine in list(_TESS_OPEN):
        # Not one a read is still inside. The read threads are daemons now (see
        # _DaemonPool), so the process can reach here with a hung read still in
        # the engine; ending the engine under it is freeing memory the read is
        # using, at exit. Left open, the process ends and takes it anyway.
        if getattr(engine, 'reading', False):
            continue
        try:
            engine.close()
        except Exception:
            pass
    del _TESS_OPEN[:]


atexit.register(_close_engines)


def _in_process(image, config, tsv):
    """Read with the kept engine. None means "use the binary"."""
    lib = _tess_lib()
    if not lib:
        return None
    parsed = _tess_config(config)
    if parsed is None:
        return None
    oem, psm, variables = parsed
    key = (oem, variables)
    engines = getattr(_TESS_LOCAL, 'engines', None)
    if engines is None:
        engines = _TESS_LOCAL.engines = {}
    engine = engines.get(key)
    try:
        if engine is None:
            if len(_TESS_OPEN) >= MAX_ENGINES:
                return None
            engine = engines[key] = _Tesseract(lib, oem, variables)
        return engine.read(image, psm, tsv)
    except Exception as e:
        # Any failure hands the read back to the binary, permanently, and says
        # so once. That is the policy stated at the head of this section and
        # again in rpi/README.md, and this handler honoured it in NEITHER
        # direction.
        #
        # A failure inside the constructor never reached `_tess_off` at all.
        # `engine = engines[key] = _Tesseract(...)` does not assign when the
        # constructor raises, so `engine` was still None and the guard below
        # skipped both the close and the giving up. An Init2 returning
        # non-zero — no eng.traineddata where the library's NULL datapath
        # resolves, which is easily different under the systemd unit from the
        # shell the binary was tried in — therefore printed nothing, left
        # `_TESS_LIB` live, and made the rig re-attempt TessBaseAPICreate and
        # the LSTM model load on EVERY read for the rest of the shift before
        # running the binary anyway. Not permanent, not one line in the log,
        # not one line at all.
        #
        # And the comment that stood here claimed the opposite policy — "this
        # one is dead; the next read builds a fresh one. Twice in a row and the
        # library is the problem" — which nothing counted and nothing
        # implemented: a single exception inside read() already turned the
        # library off for good. Two texts said permanent, one said retry, and
        # the code did one of each depending on where the failure landed.
        #
        # Permanent is the right one and is the one the driver was promised. A
        # rig that reads slowly is working; a rig spending an LSTM model load
        # per read and then reading with the binary anyway is the worst of
        # both. `UBERSCAN_TESSERACT=binary` is still the way back.
        engines.pop(key, None)
        if engine is not None:
            try:
                engine.close()
                _TESS_OPEN.remove(engine)
            except Exception:
                pass
        _tess_off(str(e))
        return None


def ocr(image, config=OCR_CONFIG):
    # One engine call, in its slot (OCR_SLOTS): the binary's too, which is a
    # whole process reading on a core.
    with _engine_slot():
        out = _in_process(image, config, tsv=False)
        if out is not None:
            return out
        return pytesseract.image_to_string(stage_for_ocr(image), config=config)


def tsv_rows(image, config=OCR_CONFIG):
    """Tesseract's per-word table for this image, without the header line.

    The library returns the rows alone and the binary writes a header above
    them; the difference is dealt with here rather than by every caller.
    """
    with _engine_slot():
        out = _in_process(image, config, tsv=True)
        if out is not None:
            return out.splitlines()
        return pytesseract.image_to_data(stage_for_ocr(image),
                                         config=config).splitlines()[1:]


def ocr_lines(image, config=OCR_CONFIG):
    """OCR that also says where each line was. Returns (text, lines).

    Same engine and the same one pass as ocr(), just asked for its layout as
    well, so this costs nothing extra. The boxes are what let a crop that has
    slid off the card find its way back on.
    """
    rows = [r.split('\t') for r in tsv_rows(image, config)]
    grouped = {}
    order = []
    for r in rows:
        if len(r) < 12:
            continue
        try:
            key = (int(r[2]), int(r[3]), int(r[4]))       # block, paragraph, line
            left, top, width, height = (int(r[6]), int(r[7]), int(r[8]), int(r[9]))
            conf = float(r[10])
        except ValueError:
            continue
        word = r[11].strip()
        # -1 marks a box with no text in it; an empty word carries no position.
        if not word or conf < 0:
            continue
        if key not in grouped:
            grouped[key] = {'top': top, 'bottom': top + height,
                            'left': left, 'right': left + width, 'words': []}
            order.append(key)
        line = grouped[key]
        line['top'] = min(line['top'], top)
        line['bottom'] = max(line['bottom'], top + height)
        line['left'] = min(line['left'], left)
        line['right'] = max(line['right'], left + width)
        line['words'].append(word)

    lines = []
    for key in order:
        line = grouped[key]
        line['text'] = ' '.join(line['words'])
        del line['words']
        lines.append(line)
    return '\n'.join(l['text'] for l in lines), lines


# The crop, and why it is not learned any more.
#
# It used to find itself: fit the box to wherever the payout and the lines
# under it landed, widen when reads failed, tighten when they worked, with
# agreement counting and settling times to keep it honest. It was careful and
# it still could not converge, because it was chasing something that genuinely
# moves. A rig logged **sixteen crop moves in eighteen minutes** — 0.70, 0.45,
# 0.70, 0.54, 0.74, 0.54, 0.71, 0.82, 0.92, 0.66, 0.46, 0.80 — never settling,
# and spending the gaps reading whichever slice the last move had chosen.
#
# Nothing was wrong with the fitting. An UberX card and a Shop & Deliver card
# are different heights; a two-leg card is taller than a one-leg card. Every
# one of those moves was a correct fit to the card in front of it, and the next
# card wanted a different box. A crop learned from the last offer is always the
# wrong shape for the next one.
#
# So it is derived instead. Two things are known without learning anything:
# how much of the quad is card (card_share_of_quad, measured per read), and
# that the card is aimed at the middle of the frame. That is enough to place a
# box, it costs nothing, it cannot drift, and it is right for the *current*
# card rather than the last one.
#
# Slack on top of the card's own height, to cover the card not being perfectly
# centred and card_share erring low by design (it assumes the shortest phone
# there is). A fifth of the screen is about a centimetre of aim.
CROP_SLACK = 0.20


# All of the quad: the crop a ⌖ read takes. See Geometry.whole.
WHOLE_SCREEN = (0.0, 0.0, 1.0, 1.0)


def centred_roi(card_share, slack=CROP_SLACK):
    """The box to read, given how much of the quad the card takes up.

    Centred, because that is where the card is put. Never taller than the quad
    and never so tall that it is not a crop at all — on a mount close enough
    that the visible screen is nearly all card, the honest answer is to read
    all of it, and this returns that.
    """
    height = min(1.0, float(card_share) + slack)
    return [0.0, (1.0 - height) / 2.0, 1.0, height]


# A payout this close to the top edge of the crop, as a fraction of the crop's
# height, is not trusted to be whole.
TOP_EDGE = 0.02


# UBER'S NAVIGATION BANNER: where the trip is going, in white on a black band
# at the top of the screen — "<turn> <road>" over "<n> <Street> / <Town>, GA"
# for a customer, "<Store> (<street>)" over the store's door for a pickup. The
# card box is the lower half of the screen and never sees it, and the
# whole-screen read did: preprocess() turns a page dark side up as a whole, a
# light map is left as it is, and tesseract is told not to retry inverted
# (OCR_CONFIG), so the banner's white letters came back as "GEE @ oe «ae |
# r-) peste g eda". The owner's snaps of 12 Nov: 6 of 10 presses had the
# navigation up, the held end said "no house no." under a banner printing the
# whole door, and the rig's log said "a street and no address the rig would
# accept" 144 times off the map's street labels.
#
# So on a whole-screen read typed uber.nav in the light theme, the band is
# found and read again on its own, inverted. Found, not placed: the screen box
# moves with the mount, and the band is the longest run of rows in the top
# NAV_BANNER_TOP of the screen whose median is under NAV_BANNER_DARK of the
# screen's own median (a light map is around 200 of 255, the banner under 60).
# On the five navigation frames of those snaps, warped from the full sensor
# frame, it was 0.05-0.30 of the screen on every one, and no run at all on the
# planner. Scaled by NAV_BANNER_SCALE first: at the warp's own size the
# second line's smaller type lost "<n> <Street> Ln" on two of five; at 1.5x
# all five read their destination line, and at 2x nothing more.
#
# What it costs, measured on the development box over those frames: 26-54 ms
# a band against 84-139 ms for the whole-screen read it follows, 0.31-0.47 of
# it (one blurred frame, 1.0). On the Pi that is the same ratio of a whole read
# — 1.8-4.5 s on that shift's `auto whole-screen` reads, so 0.6-1.8 s more —
# an ESTIMATE, not measured on the Pi; and only on the unpressed navigation
# read, once a SCREEN_AUTO_EVERY at most, never on a card read.
NAV_BANNER_TOP = 0.40
NAV_BANNER_DARK = 0.5
NAV_BANNER_SCALE = 1.5
# ...and a run shorter than this share of the screen is a dark line, a pill or
# a button, not the banner: the banners on file were 18-28% of it.
NAV_BANNER_MIN = 0.08


def nav_banner_rows(grey):
    """(top, bottom) rows of the navigation banner in a warped screen, or
    None: see NAV_BANNER_TOP."""
    h = grey.shape[0]
    if h < 20:
        return None
    level = float(np.median(grey))
    rows = np.median(grey[:int(h * NAV_BANNER_TOP)], axis=1) < level * NAV_BANNER_DARK
    best, i = None, 0
    while i < len(rows):
        if rows[i]:
            j = i
            while j < len(rows) and rows[j]:
                j += 1
            if best is None or j - i > best[1] - best[0]:
                best = (i, j)
            i = j
        else:
            i += 1
    if best is None or best[1] - best[0] < h * NAV_BANNER_MIN:
        return None
    return best


def read_nav_banner(screen):
    """The navigation banner's text off a warped screen, read inverted, or
    None when the screen has no banner: see NAV_BANNER_TOP."""
    grey = to_grey(screen)
    rows = nav_banner_rows(grey)
    if rows is None:
        return None
    band = cv2.bitwise_not(grey[rows[0]:rows[1]])
    band = cv2.resize(band, None, fx=NAV_BANNER_SCALE, fy=NAV_BANNER_SCALE,
                      interpolation=cv2.INTER_CUBIC)
    band = cv2.createCLAHE(clipLimit=2.5, tileGridSize=(8, 8)).apply(band)
    return ocr(band) or None


def money_is_clipped(lines, image_height):
    """True when the payout sits flush against the top of the crop.

    This is the failure that costs money rather than time. A crop that has slid
    down over the card cuts the payout off at the eyes, and half a line of
    digits still reads as digits — a "4.95" rating with its top shaved became a
    $45.00 offer in testing, which is a confident ACCEPT on a $7 job. There is
    no sign of trouble in the text itself, so the only evidence is geometric: a
    card read from the right place has its service badge above the payout, never
    the payout hard against the edge.
    """
    if not lines or not image_height:
        return False
    money = [l for l in lines if OP.find_pay(OP.normalize(l['text'])) is not None]
    if not money:
        return False
    return min(l['top'] for l in money) <= TOP_EDGE * image_height


# Ceiling on the warp used for a read. Without one, a crop that has re-fitted
# itself thin asks for a proportionally taller screen — a 0.18-high crop wants
# 5000px, which is a 40MB warp and an OCR pass to match. That is the difference
# between a scanner that stutters and one that stops.
MAX_READ_HEIGHT = 2200


# A CROP WITH NOTHING BRIGHT IN IT IS NOT HANDED TO TESSERACT.
#
# 29 Oct, two windows (20:04-20:25 and 21:32-21:37): the phone's screen was
# off, the box held a black screen and the sensor's noise, and every read of it
# took a median 15.9-25.0s against 1.5-2.6s either side — CPU 67-74°C, no
# throttling. The time was tesseract's: handed a crop of noise it finds a word
# in every speck, and the seven crops kept from those windows read 1.2-2.3KB of
# noise words each, where a card reads 50-230 bytes. Twenty seconds of the
# reader on a black screen is twenty seconds a card arriving waits behind it.
#
# The test is the crop's BRIGHT end, not its average. A dark-mode card is dim on
# average — this repo has a lit screen on record reading 4 and a night-time card
# reading 6 (exposure.LIT_ENOUGH's note) — but its text is the brightest thing
# on the phone, so a high percentile finds it where the mean cannot. 99.5th,
# because the noise's own hot pixels sit in the top half-per-cent of a black
# crop and a payout's strokes are far more than that of a card.
#
# Measured on `fitted` crops (what this is asked of; scans/unparsed keeps the
# same picture), the 99.5th percentile:
#
#   no text at all — 24 crops kept on the owner's shifts 12-29 Oct, the 29
#   Oct black-screen crops among them, every one looked at:  1-9, of which
#   the black screens 1-6 (29 Oct's six: 3-6) and the other two a dim cabin
#   seen through an empty mount (8 and 9)
#   real text — the dimmest card on file, a light-mode Exclusive card on a
#   screen turned nearly all the way down (17 Oct, mean 13.8):  23
#   rendered — testcards' UberX card, dimmed and mounted with sensor noise in
#   a cabin reading 2, read through this Scanner: the payout still read at 14
#   (light) and 13 (dark mode, the box reading 4 — the card the note under
#   scan_pi's STALL_SAY says the reader can read) and not at 12 or under in
#   either theme, where those reads ran 1.6-2.9s against 0.1-0.4s
#   rendered black noise like 29 Oct's (mean 1, sigma 1-3): 2-4
#
# The floor is 9: the bottom of the readable rendered cards (13) is 4 levels
# and half as bright again above it, the dimmest real card (23) two and a half
# times it, and the brightest of 29 Oct's black crops (6) 3 levels under it.
# Not wider on the dark side on purpose: a skip that drops a readable card
# costs a fare, a read that wastes 20s costs 20s, so the floor sits just under
# where the reader stops reading anyway rather than in the middle of the gap.
#
# Taken on every fourth pixel of every fourth row: the crop is about 900x800,
# so that is ~45,000 pixels and well under a millisecond, and over the 365
# pictures on file it gave the full picture's figure to within a level on 362
# of them, 2-9 levels off on three bright ones, and moved none across the
# floor. Strided, not averaged down: an area resize smooths the
# strokes of small text toward the background as well as the noise.
DARK_SKIP_BELOW = 9
DARK_SKIP_STRIDE = 4
DARK_SKIP_PERCENTILE = 99.5


def bright_end(grey):
    """The 99.5th percentile of a greyscale crop, on a strided sample of it."""
    sample = np.asarray(grey)[::DARK_SKIP_STRIDE, ::DARK_SKIP_STRIDE]
    if sample.size == 0:
        return 0.0
    return float(np.percentile(sample, DARK_SKIP_PERCENTILE))


# Scanner.geometry's "the Scanner's own corners", told apart from None, which
# is a quad of its own: no corners, read the whole frame.
_OWN_QUAD = object()


def framed_quad(geom):
    """The read's corners in the frame it was handed: the sensor's corners as
    they are (the same object, so the warp is the one it always was) unless
    the frame is a window of the sensor (Geometry.origin), and then moved by
    the window's corner. The homography of a moved quad is a different matrix
    and warpPerspective's fixed-point sampling can land a level apart on a
    pixel here and there; the suites hold lite's crop to the same parses, not
    the same pixels. Refused (the review of 25 Dec 2026): warping the window
    by the sensor quad's own matrix times a translation by the origin, in
    float64, so the two would match. Over 30 random 1,400 px mounts on noise
    it changed nothing worth a second code path: 10,450 pixels a level apart
    against the moved quad's 10,578 (0.05% of either), the worst one level
    in both — warpPerspective quantises each source position to 1/32 px, and
    an origin's worth of float64 lands it across that step either way."""
    origin = getattr(geom, 'origin', None)
    if origin is None:
        return geom.quad
    return (np.asarray(geom.quad, dtype=np.float32).reshape(4, 2)
            - np.asarray(origin[:2], dtype=np.float32))


class Geometry:
    """The corners and the crop one read is taken against, frozen.

    The read runs on a thread of its own now, while the loop that holds the
    camera keeps going — and that loop moves the corners. The tracker eases
    them 35% toward a candidate every 0.4s, a re-lock replaces them outright,
    and a box drawn on the live view replaces the crop as well. Reading
    `scanner.quad` from inside the read would mean warping a frame captured at
    one moment against corners measured at another, which is the one thing a
    homography must never do: the crop lands somewhere the card is not, and
    that reads exactly like no offer being on screen.

    So the geometry is taken once, at the moment the frame is handed over, and
    a read becomes a pure function of (frame, geometry). The two fields a read
    *measures* — the card's share of the quad, and which way up the ink is —
    are written here rather than on the Scanner, and folded back by whoever
    collects the result. One writer, on the thread that owns the loop.
    """

    __slots__ = ('quad', 'roi', 'fixed_card_share', 'card_share',
                 'card_height', 'ocr_height', 'dark_mode', 'whole', 'card_finder',
                 'skip_dark', 'card_box', 'origin', 'sensor_shape')

    def __init__(self, quad=None, roi=None, fixed_card_share=None,
                 card_share=CARD_SHARE, card_height=CARD_HEIGHT,
                 ocr_height=OCR_CARD_HEIGHT, dark_mode=None, whole=False,
                 card_finder=True, skip_dark=True, card_box=None,
                 origin=None, sensor_shape=None):
        self.quad = quad
        # Where the frame handed over sits in the sensor frame, (x0, y0), when
        # it is a window of it (read_window; lite's crop in scan_pi) and not
        # the whole: the quad stays in SENSOR pixels, here and everywhere
        # else, and only the warp is moved by this. `sensor_shape` is the
        # whole frame's (h, w), for what measures the quad against the frame
        # (card_share_of_quad, touches_edge): measured against the window
        # instead, a quad near the window's edge reads as running off the
        # frame, the card's share moves, and with it the height the read is
        # warped to. Both None: the frame is the whole sensor, as it always
        # was, and every path is the one it was.
        self.origin = origin
        self.sensor_shape = sensor_shape
        self.roi = roi
        # The crop that last rescued this card's payout, to be read first, or
        # None (CARD_BOX_FOR; Scanner.card_box). Frozen here with the rest, so
        # the read in flight is taken against the memory as it stood when its
        # frame was handed over, whatever the loop forgets meanwhile.
        self.card_box = card_box
        # Whether a crop with nothing bright in it is left unread (see
        # DARK_SKIP_BELOW). scan_pi turns it off for a ⌖ press's reads: the
        # driver asked, so the reader is asked, however dark the screen.
        self.skip_dark = skip_dark
        # Whether a read that found a journey and no payout may look above the
        # drawn card box for a taller card. See Scanner._look and cardfind.py;
        # config "cardFinder": false and --no-card-find turn it off.
        self.card_finder = card_finder
        # Read ALL of the screen box, not the card crop inside it: what a ⌖
        # press asks for, because a trip planner's addresses sit outside where
        # the offer cards land. The warp is unchanged — the same pixels per
        # letter as a card read — so only the crop differs.
        self.whole = whole
        self.fixed_card_share = fixed_card_share
        self.card_share = card_share
        self.card_height = card_height
        self.ocr_height = ocr_height
        self.dark_mode = dark_mode

    @property
    def crop_box(self):
        if self.whole:
            return list(WHOLE_SCREEN)
        return self.roi if self.roi else centred_roi(self.card_share)

    @property
    def read_height(self):
        if not self.ocr_height:
            return self.card_height
        return int(min(max(self.card_height, round(self.ocr_height / self.card_share)),
                       MAX_READ_HEIGHT))


def worth_a_second_look(parsed):
    """Is this a reading a different page-segmentation mode might rescue?

    Only one that found no payout but did find the journey — a second opinion
    about a card the reader could not see at all is not a recovery, it is a
    guess.

    `deliverBy` on both counts, because a delivery card has no minutes: it
    states a deadline instead. Gated on minutes alone this was dead code for one
    of the three card shapes the rig reads — over 591 rendered delivery reads it
    fired ZERO times, against 10% of ride reads and 13% of shop reads.

    `is not None`, not truthiness. `deliverBy` is minutes since midnight, so a
    card saying "Deliver by 12:00 AM" carries 0 — falsey — and a truthiness test
    would leave this dead through the one hour it is most likely to be read.
    This rig is driven past midnight.
    """
    return bool(parsed['pay'] is None
                and (parsed['minutes'] or parsed['deliverBy'] is not None))


def second_look_agrees(first, second):
    """May the second reading replace the first?

    Only if it found a payout AND still agrees about the journey. A second
    opinion that also rewrites the journey is not a recovered payout, it is a
    different reading, and there is nothing here to say which of the two is
    right.

    The deadline counts as part of the journey. On a ride card this pins the two
    numbers the rate is made of; on a delivery card `minutes` is None on BOTH
    sides — degenerate on 591 of 591 reads — so `miles` alone was carrying it,
    and on some readings miles was None on both sides as well, leaving nothing
    at all anchoring the swap. Meanwhile the deadline, which is what rate()
    divides the payout by on this card shape, was the one field free to move: a
    retry shifting 7:15 PM to 9:15 PM turns $49.79/hr into $13.80/hr, and to
    6:45 PM into a confident $143/hr. It costs nothing to close — every real
    recovery measured agreed about the deadline already.
    """
    return bool(second['pay'] is not None
                and second['minutes'] == first['minutes']
                and second['miles'] == first['miles']
                and second['deliverBy'] == first['deliverBy'])


# How far above the drawn card box a found card's top must be before it counts
# as a taller card, as a fraction of the screen box's height. Below this the
# found card starts inside the drawn box, or level with it — the card the box
# was drawn on, which the read just failed on for some reason a bigger crop
# cannot fix. Also the least room above the box the finder is asked to look in.
TALLER = 0.005


def drawn_card_box(roi):
    """Is this crop a card box the driver drew inside the screen box?

    Not the whole box (a screen box drawn with No card box, cropbox.PIN_WHOLE)
    and not the centred crop a detected screen is read through (roi None): the
    finder looks above a box somebody drew round ONE card, which is the only
    crop that is the wrong height for the next card by construction.
    """
    return roi is not None and [float(v) for v in roi] != list(WHOLE_SCREEN)


def room_above(roi):
    """Is there any of the screen box above the drawn card box to look in?

    One answer for two askers: Scanner._look, before it asks the finder, and
    scan_pi's setup line, which says whether the finder can ever be asked.
    """
    return drawn_card_box(roi) and float(roi[1]) > TALLER


# The journey figures a rescued read may not move. See rescue_refused.
JOURNEY = ('minutes', 'miles', 'deliverBy')


# How far the drawn card box is raised over a DoorDash stops card, as
# fractions of the screen box's height, its bottom kept (Scanner._look). The
# owner's 31 Oct reads came in two shapes: the payout flush on the box's top,
# which any raise clears, and the box starting at the journey line, whose top
# is 0.06 of the screen under the payout's (testcards.dd_stores_screen draws
# them 0.455 and 0.515 apart, the rig's frame 0.453 and 0.513). The first
# step clears that with the 2% of the crop money_is_clipped asks of a payout
# to spare; the second is for a screen box drawn looser than the one the
# frames were read through. Not further: past 0.18 the crop takes in the map's
# label and most of the map, and a crop that far from the box is no longer
# the card the box was drawn for.
RAISE_STEPS = (0.09, 0.18)


def raise_journey(got):
    """The journey a raised read of a DoorDash stops card must agree with, or
    None when the box's read is not one to raise (Scanner._look).

    A read with no payout whose text names a stops line (OP.stops_line) and
    whose journey is read: its own parse, or — the payout flush on the box's
    top, money_is_clipped having emptied it to parse('') — the parse of the
    clipped text, for its journey alone (rescue_refused reads nothing else of
    it). None for every other read: one with a payout, one with no journey
    (as the finder's: nothing for a raised read to be held to — see
    rescue_refused's stacked card), and every card that is not DoorDash's
    stops card.
    """
    text = got.get('text') or ''
    if got['parsed']['pay'] is not None or not OP.stops_line(text):
        return None
    journey = OP.parse(text) if got.get('clipped') else got['parsed']
    if not (journey['minutes'] or journey['deliverBy'] is not None):
        return None
    return journey


# THE CROP THAT LAST RESCUED THIS CARD'S PAYOUT IS READ FIRST, WHILE IT IS UP.
#
# The owner's rig, 2 Nov (build b309e12, Pi 4), one health line: "35 reads, 25
# complete; median 2295ms; ... 2 read the payout off a taller card found above
# the card box; 2 raised +4559ms median". A DoorDash stops card read through a
# box drawn round an Uber card pays, on EVERY read, for the box's read (which
# fails: no payout, or the payout flush on its top) and then the finder's read
# of the sheet and/or the raised re-reads — four and a half seconds on top of
# the read, during which nothing else is read. And that is not once per card:
# a card with a payout is read again on every verify beat (scan_pi's
# next_verify) for the thirty-odd seconds DoorDash leaves it up, and every one
# of those reads starts from the box again, fails again, and is rescued again
# by the same crop as the read before.
#
# So the crop that rescued it — the sheet the finder found, or the box raised —
# is remembered (Scanner.card_box), and the next read of the SAME card is taken
# through it first. Nothing about the payout is remembered: each read reads its
# own payout off its own crop, and is kept only under every rule the rescue it
# repeats was kept under (card_box_refused) — its own money_is_clipped (in
# _read_box), the same journey to the figure, one dollar figure, printed as a
# card prints one, and a stops line when the card it was learned on had one.
# Refused, the read falls through to the drawn box and the whole chain exactly
# as before, so what a refusal costs is the one read of the remembered crop.
#
# "The same card" is the journey. A different card is read the moment it is,
# because a journey moved refuses the remembered crop — and the memory is
# dropped by every read that did not keep it (Scanner.settle), by a whole-screen
# read, by a box drawn or a calibration replaced (forget_card_box, from
# scan_pi), by the accumulator starting a new card (scan_pi's digest), and when
# it is CARD_BOX_FOR old.
#
# How long a crop is remembered after the read that last kept it, in seconds of
# the monotonic clock. The verify beat is at most VERIFY_MAX (6s) apart on a
# card that holds still, and a read is 2.3s median on the rig with the raise in
# it, so a card still up is read again well inside this; a gap longer than it
# is the card gone, or the reader stuck, and either way the next read is no
# longer "the next read of this card". Short on purpose: the journey check is
# what stops a wrong card, this only stops a stale crop being tried at all.
CARD_BOX_FOR = 15.0


def card_box_refused(memo, got):
    """Why a read through the remembered crop may NOT stand, or None when it
    may (Scanner._look; the crop is Scanner.card_box).

    The rules are the rescue's own, because this read IS that rescue made again
    without the reads that found it: no payout (money_is_clipped has already
    emptied a clipped one, in _read_box), then rescue_refused against the
    journey the rescued read had, then — when that read's text had DoorDash's
    stops line — a stops line in this one, as the raise and the finder's sheet
    demand. Stricter than rescue_refused on the journey: every figure must be
    the one remembered, None included, so a read that lost a figure the
    rescued read had is not held to less than the card it is claiming to be.
    """
    parsed = got['parsed']
    if parsed['pay'] is None:
        return 'no payout%s' % (' (clipped)' if got.get('clipped') else '')
    for key in JOURNEY:
        if parsed[key] != memo['journey'][key]:
            return 'it reads a different %s from the card it was learned on' % key
    refused = rescue_refused(memo['journey'], parsed, got.get('text') or '')
    if refused is None and memo['stops'] and not OP.stops_line(got.get('text') or ''):
        refused = 'no stops line in it'
    return refused


def rescue_refused(box, found, found_text):
    """Why the read of the found card may NOT replace the read of the drawn box,
    or None when it may.

    Each clause after the first closes a wrong figure that reached a whole
    reading on rendered screens without it (rpi/test_pipeline.py holds each):

      - no payout in the found card either: nothing was rescued;
      - it rewrites a journey figure the box read. A dark card stacked above
        the offer, with no button of its own, is one sheet with it, so the
        walk up from the Match bar runs through both — and the read of both
        took the upper card's 3.1 mi. Without this clause, on 76 of 144
        rendered frames of that screen: $14.48 at 3.1 mi, complete, priced,
        and not this offer. With it, none;
      - its payout is not printed the way a card prints one (OP.pay_is_printed).
        A card printing "$14." read off the found crop as $14.00, complete and
        priced. (None of the 288 rendered frames of the two taller cards read
        that way on their own; the card has to be drawn so. The rule was
        written for "$14." and "$14. 48", each priced $14.00 where the card
        said $14.48, on frames lost with the machine they were measured on.
        find_pay now joins "$14. 48" to $14.48 — OP.PAY_CENTS_SPLIT — so
        that one is printed to the cent and passes; and reads "$14." as no
        payout at all — OP.CENTS_LOST — so that one is refused by the first
        clause. This one still holds a whole dollar with nothing of a
        headline after it, "$14 x". It also held DoorDash's whole-dollar
        "$14 incl. tips" until OP.HEADLINE_LABEL took that label: through
        an Uber-shaped box every one of 48 rendered frames of such a stops
        card read no payout, the finder's sheet refused here; now each
        reads $14.00 off it — rpi/test_money.py.)
      - its text holds a second dollar figure (OP.payout_figures). A found
        crop is one card from its button up; two figures in it are two cards,
        and the larger one — the one find_pay takes — need not be this
        offer's. A card stacked above a DoorDash-shaped one with no button of
        its own ($22.75, 3.1 mi over $9.40, 9.8 mi, "Deliver by 7:15 PM"),
        with the box drawn between the "9.8 mi" and "Deliver by" lines, so
        the box read the deadline alone: the found read took $22.75 and the
        7:15 deadline, agreed with the box on the one figure it had, and was
        rescued — complete, and not this offer — on 3 of 60 frames over ten
        mount widths (the other 57 read the deadline differently and were
        refused by the clause above). The lower card's "$9 . 40" read as a
        bare "$9", which is no headline, so one_card did not cut the text
        there. With this clause, none of the 60; what it costs the cards that
        ARE one card is in rpi/README.md, under A card taller than the card
        box.

    The other half of the stacked card's case is not here because it is asked
    first: a box that read NO journey is never rescued at all (see _look),
    since there is then nothing for the found card's figures to be held to.
    With the box drawn under the "Est. delivery" line, and that asked after
    the finder instead of before it, 78 of 144 frames of the stacked screen
    were rescued at its 3.1 mi.
    """
    if found['pay'] is None:
        return 'no payout in the found card either'
    for key in JOURNEY:
        if box[key] is not None and found[key] != box[key]:
            return 'it reads a different %s from the box' % key
    if OP.payout_figures(found_text) > 1:
        return 'it holds a second dollar figure \u2014 more than one card'
    if not OP.pay_is_printed(found_text):
        return 'its payout is not printed the way a card prints one'
    return None


class Scanner:
    """Holds the motion gate and the agreement counter across frames."""

    def __init__(self, quad=None, agree_to_lock=2,
                 card_height=CARD_HEIGHT, config=OCR_CONFIG, roi=None,
                 ocr_height=OCR_CARD_HEIGHT, card_share=None, card_finder=True):
        self.quad = None if quad is None else np.asarray(quad, dtype=np.float32)
        # Whether a card taller than the drawn card box may be looked for above
        # it. See Geometry.card_finder.
        self.card_finder = bool(card_finder)
        # A fixed override for the crop, as fractional (x, y, w, h) of the
        # warped screen. Left None — which is the normal case — the crop is
        # derived per read from the measured geometry, which is what stops it
        # wandering. See centred_roi.
        self.roi = roi
        # And an override for what the quad *is*. Measured per read normally,
        # because the quad is a phone screen and the card is half of one — but
        # a box someone drew by hand around the card is all card, and measuring
        # it as half a screen warps it twice as tall as the reader can use,
        # only to shrink it back down again against MAX_OCR_PIXELS. Same text,
        # three times the work, and smaller by the time it is read.
        self.fixed_card_share = card_share
        self.agree_to_lock = agree_to_lock
        self.card_height = card_height
        self.ocr_height = ocr_height
        self.config = config

        # The card's share of the quad, which is CARD_SHARE only while the
        # whole screen is in frame. Measured from the first frame that arrives,
        # because it takes the frame's shape to know whether the quad is the
        # whole screen or just the part of it that fitted.
        self.card_share = CARD_SHARE if card_share is None else float(card_share)

        # Which way up the ink was last time, so the answer is steady across
        # reads. None until the first card has been looked at.
        self.dark_mode = None
        self._prev = None
        self._dirty = True      # first frame always reads
        self.last_diff = 0.0    # how much the picture moved, for callers that care
        # How long the motion gate held the last read back, in ms: from the
        # first frame that moved to the frame it settled on (should_read's
        # True), on the monotonic clock; None before any, or for the first
        # frame, which reads with nothing to settle from. A measurement for
        # scan_pi's health line ("time: wait ..."), never a decision: the
        # owner's Pi read a card in 392 ms on the bench and took 847-975 ms a
        # read idle on the road, and this is one of the places the rest goes.
        self.gate_ms = None
        self._dirty_at = None
        self._sig = None
        self._agree = 0
        self.dropped = 0
        # Reads where the payout was only found on the second look. Worth a
        # counter: if this climbs on a rig, the mount is producing the exact
        # shape of frame the default segmentation mishandles.
        self.recovered = 0
        # ...and reads whose payout came from a card found above the drawn
        # card box. See _look.
        self.rescued = 0
        self.locked = False
        self.last = None
        # The crop that last rescued a payout off the card on screen, read
        # first on the next read of it (CARD_BOX_FOR), or None. A dict:
        # `box` (fractions of the warped screen, as `crop`), `journey` (the
        # rescued read's JOURNEY figures), `stops` (its text had a stops line),
        # `by` ('finder' or 'raised', for rescuedBy), `dark` (the polarity it
        # was read with), `roi` (the drawn box it was learned against) and `at`
        # (the clock below, when a read last kept it). Written only by settle()
        # and forget_card_box(), on the loop's thread.
        self.card_box = None
        # ...and why it was last forgotten, for the log; None until it is.
        self.card_box_forgot = None
        # The clock CARD_BOX_FOR is judged on: monotonic, because it is only
        # ever an interval (a wall clock NTP steps would age a crop an hour in
        # one tick, or keep one for ever). An attribute so a test can drive it.
        self.clock = time.monotonic

    def forget_card_box(self, why):
        """Drop the remembered crop (see CARD_BOX_FOR). `why` is kept for the
        log. A no-op when there is none."""
        if self.card_box is not None:
            self.card_box = None
            self.card_box_forgot = why

    def _card_box_for(self, whole):
        """The remembered crop a read taken now may try first, or None.

        Not on a whole-screen read (it reads the screen box, not a card), not
        with the finder off (cardFinder is the one switch for reading outside
        the drawn box, and this crop is the finder's or the raise's), not past
        CARD_BOX_FOR, and only against the drawn box it was learned against —
        a crop as fractions of the screen box means nothing under another box.
        Not forgotten here: this is asked by properties as well as by reads.
        """
        memo = self.card_box
        if memo is None or whole or not self.card_finder or not room_above(self.roi):
            return None
        if [float(v) for v in self.roi] != memo['roi']:
            return None
        if self.clock() - memo['at'] > CARD_BOX_FOR:
            return None
        return memo

    def geometry(self, whole=False, skip_dark=True, quad=_OWN_QUAD, origin=None,
                 sensor_shape=None):
        """A frozen copy of everything a read is taken against. See Geometry.

        `whole`: read the whole screen box rather than the card crop — see
        Geometry.whole. `skip_dark`: leave a crop with nothing bright in it
        unread — see DARK_SKIP_BELOW. `quad`: the corners to freeze, when the
        caller already took them to cut its frame by (scan_pi's lite crop
        cuts the read's window from one quad and freezes that same one, so
        the window and the corners cannot come from two moments); this
        Scanner's own by default. `origin`, `sensor_shape`: see Geometry.
        """
        return Geometry(quad=self.quad if quad is _OWN_QUAD else quad, roi=self.roi,
                        fixed_card_share=self.fixed_card_share,
                        card_share=self.card_share,
                        card_height=self.card_height,
                        ocr_height=self.ocr_height,
                        dark_mode=self.dark_mode,
                        whole=whole,
                        card_finder=self.card_finder,
                        skip_dark=skip_dark,
                        card_box=self._card_box_for(whole),
                        origin=origin, sensor_shape=sensor_shape)

    @property
    def crop_box(self):
        """The box to read this frame, derived rather than remembered.

        Nothing here carries over from the last read. That is the point: a crop
        learned from the last offer is the wrong shape for the next one, since
        an UberX card and a Shop & Deliver card are different heights and a
        two-leg card is taller than a one-leg card. Deriving it costs nothing
        and is right for the card actually in front of the camera.

        Delegated rather than restated. This and `read_height` below were a
        byte-for-byte second copy of Geometry's, and both copies were live:
        Geometry's are what `_look` reads, these are what scan_pi reads for the
        health line and for the crop outline on the live view. Two answers to
        one question drift, and the two that would have drifted here decide
        which pixels tesseract is handed — so a shift could have been read
        through one crop and reported as another.
        """
        return self.geometry().crop_box

    @property
    def read_height(self):
        """Warp height for a read, as opposed to for a picture of the screen.

        The crop is going to be scaled up to the reader's size anyway, so warp
        the screen tall enough that it arrives there directly: same pixels, one
        resampling instead of shrinking and stretching back.

        Crucially this is derived from how much of a screen a card *is*, not
        from how much of the screen the crop keeps. Those look interchangeable
        and are not. Text size in the finished image depends only on this
        height, so deriving it from the crop ties the two together backwards:
        widening the crop to stop clipping the payout would shrink the warp,
        and the text would come out smaller than before — the crop would keep
        more of the card and read less of it.

        What it *is* derived from is the card's share of this quad, measured
        (self.card_share), not the whole-screen constant. On a mount close
        enough to clip the map away the quad is most of the way to being the
        card already, and warping as though it were half a screen makes a
        picture nearly twice as tall as the reader can use.

        Delegated, for the reason given on `crop_box` above: Geometry is the one
        home for both formulas.
        """
        return self.geometry().read_height

    def _motion(self, frame, scale=None):
        """How much the picture changed, over the phone rather than the cabin.

        The statistic is a mean over every pixel it is given, so whatever is not
        phone divides the signal down. On this rig the phone is about a quarter
        of the frame — scan_pi's own framing note says "perhaps a third", "call
        it 160 pixels across" of 480 — and the rest is a dark cabin that does
        not change, so a card appearing scored a fraction of what it should.

        Measured on rendered cards mounted in a rendered cabin at 25%, 33% and
        45% of the frame, over blank-to-card and card-to-card transitions in
        both themes: the whole-frame statistic missed 10 of 18, and the same
        statistic over the phone window missed none of them. Every miss was in
        dark mode or a card-to-card swap. A card appearing on a dark-mode phone
        at the documented framing scored 4.59 against a threshold of 6.0 — and
        because that leaves `card_on_screen` false, neither the resample burst
        nor the verify beat can fire either, so the card is not read late, it is
        not read at all. This rig is driven at night.

        `scale` divides quad coordinates into this frame's, exactly as
        quad_window and the tracker use it. Without it, or before a quad is
        known, this is the whole frame as before — an uncalibrated rig has no
        phone to crop to, and the wide statistic is the honest one then.

        The thumbnail is a fixed size either way, so a window that changes shape
        as the tracker follows the mount still differences cleanly against the
        last one.
        """
        if scale is not None and self.quad is not None:
            frame = quad_window(frame, self.quad, scale)
        small = cv2.cvtColor(cv2.resize(frame, MOTION_SIZE, interpolation=cv2.INTER_AREA),
                             cv2.COLOR_BGR2GRAY) if frame.ndim == 3 else \
                cv2.resize(frame, MOTION_SIZE, interpolation=cv2.INTER_AREA)
        if self._prev is None:
            self._prev = small
            return CHANGE_T + 1
        diff = float(np.mean(cv2.absdiff(small, self._prev)))
        self._prev = small
        return diff

    @property
    def settled(self):
        """True when the picture is holding still enough to measure anything."""
        return self.last_diff <= STILL_T

    def should_read(self, frame, scale=None):
        """True when the picture just changed and has since settled.

        `scale` is the caller's frame against quad coordinates, and passing it
        is what confines the gate to the phone. See _motion.
        """
        diff = self.last_diff = self._motion(frame, scale)
        if diff > CHANGE_T:
            # (The first moving frame starts the wait gate_ms measures; one
            # monotonic read a moving frame, nothing on a still one.)
            if not self._dirty or self._dirty_at is None:
                self._dirty_at = time.monotonic()
            self._dirty = True
            return False        # still moving; reading now would blur
        if self._dirty and diff <= STILL_T:
            self._dirty = False
            self.gate_ms = (None if self._dirty_at is None
                            else (time.monotonic() - self._dirty_at) * 1000.0)
            self._dirty_at = None
            return True
        return False

    def read(self, frame, now=None):
        """Full read of one frame, ignoring the motion gate."""
        geom = self.geometry()
        return self.settle([self._look(frame, now, geom)], geom)[0]

    def read_many(self, frames, now=None):
        """Read several frames of the same card at once. Returns one per frame.

        A verdict needs two reads that agree, and agreement is the only thing
        standing between the driver and a confidently wrong number: over
        rippling, soft, glared and dim frames, one read claiming a whole offer
        was wrong 1 time in 36, and two agreeing were wrong none. So the
        confirmation stays — it just stops being a second helping of wall clock.

        Tesseract releases the interpreter while it runs, and a Pi 4 has four
        cores that the loop was using one of. Two reads at once measured 55% of
        the cost of two in a row, which halves the time to a verdict without
        weakening the evidence by anything at all.

        The catch is that OpenMP must be pinned to one thread per instance, or
        two of them fight over all four cores: unpinned, the same pair took
        **46 seconds** against 435ms sequential. scan_pi sets it; this says so
        rather than assuming, because a hundredfold regression is not something
        to leave to an environment variable nobody mentions.

        Only the reading is concurrent. The agreement counter is applied here,
        in frame order, because "two reads said the same thing" has to mean the
        same thing every run.
        """
        geom = self.geometry()
        return self.settle(self.look_many(frames, now, geom), geom)

    def look_many(self, frames, now=None, geom=None):
        """The reading half, with nothing in it that another thread owns.

        Safe to call off the loop that holds the camera, which is the point:
        an OCR pass is 1.4s of a Pi 4 and the live view is frozen for every
        one of them if the loop waits for it. Pass the geometry captured with
        the frames — see Geometry — and hand the result to settle() on the
        thread that owns the Scanner.
        """
        frames = list(frames)
        geom = self.geometry() if geom is None else geom
        # A single frame goes through the pool too. It was read here, on the
        # calling thread — scan_pi's reader — and the engine belongs to the
        # thread, so the first single-frame read built a third engine beside
        # the pool's two: measured, 1 after a single read, 3 after a paired
        # one, lite and full alike, where lite's README and AUDITS said two.
        # ~10-14MB of model on a Pi Zero 2 W's 512MB for nothing a pool
        # thread could not read. The hop costs 0.1-0.3 ms of an 80 ms read on
        # the development box (a single read's median 80-83 ms before and
        # after, lite and full); rpi/test_tesseract.py holds the count.
        # The pool outlives the call. It used to be built per read and shut down
        # at the end of it, which was free when a read spawned a process and is
        # not now: the engine belongs to the thread, so a fresh pair of threads
        # per read meant a fresh pair of engines per read — 12 of them after six
        # paired reads, RSS 151MB to 286MB, and climbing for as long as the
        # shift lasted. Reusing the threads is what makes keeping the engine
        # mean anything.
        return list(_read_pool().map(lambda f: self._look(f, now, geom), frames))

    def settle(self, outs, geom=None):
        """Fold a batch of readings back into what the Scanner believes.

        In frame order, on one thread, because "two reads said the same thing"
        has to mean the same thing every run.
        """
        whole = geom is not None and geom.whole
        # An incomplete frame resets the counter only when the whole batch is
        # incomplete. A read is two frames 33 ms apart, and _consider used to
        # see each in turn, so a partner frame that lost its payout to glare or
        # to the crop edge, or its journey, wiped the agreement its twin had
        # just added. Measured with a real Scanner, settle() and read_the_money
        # on invented parses: [good, good], [good, no journey], [good, good]
        # published locked True, False, True — the verdict spoken and written
        # a read late — and a steady [good, no payout] never locked at all, 5
        # reads of 5, because the good frame only ever reached one agreement:
        # never journaled, never spoken, the panel saying ACCEPT over it. The
        # reset protected nothing there: an incomplete frame cannot agree with
        # a wrong complete one, and a replacement card's first complete frame
        # resets the count anyway, through its different signature. A batch
        # with nothing complete in it — a navigation screen, the card gone —
        # still resets, or a card coming back after a map would lock on one
        # read.
        some_complete = any(out['parsed'].get('complete') for out in outs)
        for out in outs:
            # ...and "two reads" means two reads of the CARD. A ⌖ press reads
            # the card plus the map or planner round it (Geometry.whole), which
            # scan_pi keeps out of the offer, the verdict and the journal — and
            # this counter is what the verdict and the journal are gated on, so
            # a reading kept out of both was still deciding them. Measured
            # through main(), one read at a time (rpi/test_loop.py): a
            # navigation screen read whole reset a card already confirmed, so
            # the next read of that same card came back unlocked and the panel
            # put the "?" back on its verdict; and a card that arrived while the
            # press was open was confirmed by the reading of it under the map,
            # and landed in the journal off ONE read of the card box. Paired
            # reads confirm each other and hide both, until the partner frame
            # loses its payout — then it is the same thing.
            if not whole and (out['parsed'].get('complete') or not some_complete):
                self._consider(out['parsed'])
            # After, not during: _look runs before the agreement counter is
            # updated, so the copy it took is the state as of the *previous*
            # read. Reporting that would have said "not locked yet" on the very
            # read that locked, which is the read the spoken verdict waits for.
            # Stamped again once the batch is folded, below.
            out['locked'] = self.locked
            self.dropped += out['dropped']
            self.recovered += out['recovered']
            self.rescued += out['rescued']
            self._remember_card_box(out, geom)
        # Every frame of the batch carries the lock as the whole batch left it,
        # because read_the_money publishes the LAST frame with a payout, and
        # when that is the partner with the journey lost it would otherwise
        # carry the state from before its twin was counted. But only a frame
        # that is the locked reading: a complete frame of another signature
        # does not, and an incomplete one carries it only over the locked
        # payout. Without that, [good $16.05, $5.00 with no journey] — the
        # glare misread unsure_payout's docstring measured — would publish the
        # $5.00 frame as confirmed, and the journal gate (rate ready and
        # locked) would write a figure no second frame ever read.
        if not whole:
            for out in outs:
                out['locked'] = self._carries_lock(out['parsed'])
        # The two things a read measures rather than is given, brought back to
        # where the next read will look for them. (The counters above are per
        # read and added up here for the same reason: two frames read at once
        # can lose an increment between them, which `self.dropped += 1` inside
        # the pool quietly could.)
        #
        # The card's share is accepted unless somebody *set* it while the read
        # was running. A read takes over a second, and in that second the driver
        # can draw a box on the live view, which pins the crop and the share
        # deliberately. Folding a measurement taken
        # against the old crop over the top of that would undo half of what the
        # button did, and leave the crop somewhere neither the driver nor the
        # code asked for.
        #
        # Deliberately not tested against the quad. The tracker allocates fresh
        # corners on every ease, so an identity check there would refuse the
        # measurement on almost every read while tracking is on — and a share
        # measured against corners a few pixels stale is a better estimate than
        # one measured a minute ago. The read itself is unaffected either way:
        # _look measures the share from the frame it was given before it sizes
        # anything, so a reading is always self-consistent.
        # Nothing comes back from a whole-screen read: it was of the screen
        # round the card — a map, a trip planner — and which way up THAT ink
        # is says nothing about the next card.
        if geom is not None and not geom.whole:
            if (geom.roi is self.roi
                    and geom.fixed_card_share == self.fixed_card_share):
                self.card_share = geom.card_share
            # Which way up the ink is has nothing to do with the corners: it is
            # a property of the screen, it is re-decided on every read with the
            # last answer only as a hint, and it is worth carrying across a
            # crop that moved.
            self.dark_mode = geom.dark_mode
        return outs

    def _remember_card_box(self, out, geom):
        """What one settled read teaches about the crop to read first next time.

        Three outcomes, and only one of them keeps a memory:

          - the read kept the remembered crop (`cardBox` 'kept'): its clock is
            renewed, so a card held up is never aged out from under its reads;
          - the read's payout was rescued off a crop the driver did not draw,
            by the finder or the raise: THAT crop is remembered, with the
            rescued read's journey for the next read to be held to;
          - anything else — a read whose payout came off the drawn box (the
            card fits the box: another card), one with no payout at all (the
            card gone, a map, a glare frame the next read can re-learn from),
            the remembered crop refused, a whole-screen read — forgets it.
            Keeping a crop past a read that could not use it would make the
            next read pay for it AND the chain.

        Learned only against the drawn box still in force: a box drawn while
        the read ran (geom.roi no longer self.roi, as settle's share test)
        leaves nothing remembered, since a crop as fractions of the old box is
        nowhere on the new one. And not without a journey to hold the next
        read to — rescue_refused never kept a read without one, but the memory
        does not lean on that.
        """
        if geom is None or geom.whole:
            self.forget_card_box('a whole-screen read')
            return
        if out.get('cardBox') == 'kept':
            if geom.card_box is not None and self.card_box is geom.card_box:
                self.card_box['at'] = self.clock()
            return
        if out.get('cropFrom') != 'found' or out['parsed']['pay'] is None:
            self.forget_card_box('the read through it was refused: %s' % out['cardBoxSaid']
                                 if out.get('cardBoxSaid') else
                                 'a read whose payout was not off a crop above the box')
            return
        journey = dict((k, out['parsed'][k]) for k in JOURNEY)
        # (And only under a drawn card box with room above it, with a crop:
        # the one place _look ever rescues, so the one place a crop can be
        # offered back — see _card_box_for.)
        if geom.roi is not self.roi or not room_above(self.roi) or not out.get('crop') \
                or not (journey['minutes'] or journey['deliverBy'] is not None):
            self.forget_card_box('nothing to hold the next read to')
            return
        self.card_box = {'box': clamp_box(out['crop']), 'journey': journey,
                         # OP.stops_line, not STORES_LINE on the raw text:
                         # that pattern's \s is ASCII, so a stops line the
                         # reader spaced with U+00A0 or U+FEFF was no stops
                         # line here while find_stores, which asks it of the
                         # line spaced, read the card's stores off it.
                         'stops': OP.stops_line(out.get('text') or ''),
                         'by': out.get('rescuedBy'), 'dark': geom.dark_mode,
                         'roi': [float(v) for v in self.roi], 'at': self.clock()}

    def _look(self, frame, now=None, geom=None):
        """Everything a read does except change what the Scanner believes.

        Split out so several can run at once, and so the whole of it can run on
        a thread while the camera loop carries on. Nothing here touches state
        another reader could be touching: the geometry is a snapshot, and the
        two fields a read measures are written on that snapshot rather than on
        the Scanner. Both readers of a pair arrive at the same answer for them.
        """
        now = time.time() if now is None else now
        g = self.geometry() if geom is None else geom
        t0 = time.perf_counter()
        # (What this read's own engine calls waited for a slot: OCR_SLOTS.)
        slot0 = slot_waited()
        if g.quad is not None and g.fixed_card_share is None:
            # Before anything is sized, work out what this quad actually is. A
            # tracked quad moves and a re-locked one can change shape, so this
            # is re-measured per read rather than settled once at startup.
            # Against the SENSOR's shape when the frame is a window of it
            # (Geometry.sensor_shape): the quad is in sensor pixels, and
            # measured against the window a quad near its edge would read as
            # running off the frame and the card's share would move.
            g.card_share = card_share_of_quad(
                g.quad, getattr(g, 'sensor_shape', None) or frame.shape)
        screen = warp(frame, framed_quad(g), g.read_height) if g.quad is not None else frame
        t1 = time.perf_counter()
        # THE CROP THAT RESCUED THIS CARD LAST TIME, FIRST (CARD_BOX_FOR).
        #
        # Read through, and kept only under card_box_refused: the payout this
        # read reports is the one it read off that crop, now, and nothing of
        # the read that taught the crop is carried but its journey to be held
        # to. Kept, `got` has its payout, so worth_a_second_look and
        # raise_journey below both say no and `rescued` stops the raise: the
        # box's read, the finder and the raised reads are all skipped, which is
        # the whole of the saving. Refused, the drawn box is read as it always
        # was and everything below runs unchanged; the refusal is said as
        # `cardBoxSaid` and settle() forgets the crop.
        #
        # With the polarity it was rescued with, not one decided off this crop:
        # a found crop decided alone came out the other way up on 22 of 183
        # rendered dark cards (see the finder's note below), and the card has
        # not changed theme since. A read that is refused for it costs one read.
        got = None
        card_box_used = card_box_said = card_box_ms = None
        memo = g.card_box
        if memo is not None and not g.whole and g.card_finder and room_above(g.roi):
            tried_from = time.perf_counter()
            tried = self._read_box(screen, memo['box'], g, dark=memo['dark'])
            card_box_ms = (time.perf_counter() - tried_from) * 1000
            card_box_said = card_box_refused(memo, tried)
            if card_box_said is None:
                got = tried
                card_box_used = 'kept'
        # Decided here rather than inside preprocess, and remembered, so two
        # consecutive reads of one still card cannot come back turned opposite
        # ways up — which is what the health line's banding number subtracts.
        # ...and the finder, and its read of the card it finds, on a spare
        # core while the box is read (_SPARE_WORKERS): asked below only if
        # the box's read loses the payout, and then already answered. The
        # condition is the finder's own outer one; `was` is the polarity hint
        # as the box's read is handed it, frozen before that read moves it.
        chain = None
        if got is None:
            if g.card_finder and not g.whole and room_above(g.roi):
                was = g.dark_mode
                chain = _ahead(lambda: self._finder_ahead(screen, g, was))
            got = self._read_box(screen, g.crop_box, g)
        g.dark_mode = got['dark']
        first = got['ms']
        t3 = time.perf_counter()
        crop_from = 'found' if card_box_used else 'drawn'
        rescued = 1 if card_box_used else 0
        finder_said = None

        # A CARD TALLER THAN THE BOX IT IS READ THROUGH.
        #
        # The card box is drawn once, round whichever card was up, and a taller
        # card puts its payout above it. On 8 Oct an Uber "Early look" card's
        # $14.48 sat across the top edge of a box drawn round a shorter
        # "Exclusive" card: the reader got "gg Pit." for the payout and the
        # rest of the card perfectly, and the panel said there was no offer.
        # Rendered the way that phone drew it (testcards.early_look_screen),
        # the box read "Pit." for it at all three mount distances tried.
        #
        # So when a read through a DRAWN card box comes back with a journey and
        # no payout — the chain above, second look and clipping included, has
        # run and failed — and there is screen above the box, the card is
        # looked for by its shape (cardfind.py) and, if the finder is sure of
        # one that starts above the box, read again through that. Not on a ⌖
        # read: that takes the whole screen box already. Not on a clipped read
        # either, and without a clause for it: a payout against the box's edge
        # leaves `parse('')`, which has no journey to be worth a look.
        #
        # Through the same helper as the read above, so the found box gets the
        # same fit, the same second look and the same clipping test — and the
        # FIRST read's polarity. Decided again off the found crop alone, 22 of
        # the 183 found crops of dark cards over the rendered set came out the
        # other way up; on a dark card in a left-hand shadow that loses the
        # payout the rescue was for.
        #
        # The reading is kept only if rescue_refused finds nothing wrong with
        # it; what it found is said as `cropFrom` on everything downstream.
        #
        # What it costs is mostly the second read, not the finder. Measured on
        # the development box (x86), 12 frames a screen: the finder 25-27ms
        # median on the taller cards, then the found card read whole, 200ms
        # (Early-look) and 243ms (two-order) median more on a 327-334ms read.
        # And not only on offer cards: a navigation sheet whose "18 min 6.2 mi"
        # line falls inside the box is sure of a card above it and pays that
        # second read on every read, 228ms median on a 143ms read, to refuse
        # it for no payout; a short sheet asks the finder on every read, 15ms,
        # and finds the sheet inside the box. On the Pi this is an ESTIMATE,
        # not measured: the same ratios on its 1.4s read, 0.8-1.0s more. No
        # guard: a reading with no payout stops the verify beat (scan_pi's
        # next_verify), so such a screen is read again only when its picture
        # changes and settles — and the health line's median read time
        # carries whatever it costs on the rig. See rpi/README.md.
        #
        # When it was asked and nothing came of it, why not is `finder`, which
        # the loop's rate-limited sample line quotes beside the reader's text:
        # a rescue that never happens otherwise looks exactly like the box
        # reading "Pit." with no finder at all.
        #
        # DoorDash's stops card is asked about on one more read: one whose
        # payout sat flush on the box's top. money_is_clipped leaves that read
        # parse(''), no journey, so worth_a_second_look never asked for it —
        # but raise_journey (below) reads its journey off the clipped text,
        # and with a journey there is something for the found card to be held
        # to. The finder knows that card now (cardfind's DD_SHEET, by its red
        # pill), so it is asked first and the raise is the fallback. Its read
        # is held to the same journey the raise would be, and to the raise's
        # one extra rule: a stops line in its own text, still DoorDash's card.
        # It is handed the screen in colour for that pill; its grey answer for
        # every other card is the one it gave the grey screen before.
        dd_journey = (raise_journey(got) if g.card_finder and not g.whole
                      and room_above(g.roi) else None)
        dd_sheet_refused = False
        if (g.card_finder and not g.whole and room_above(g.roi)
                and (worth_a_second_look(got['parsed']) or dd_journey is not None)):
            # The answer started beside the box's read, when there is one and
            # it read the found card the way up the box's read decided — it
            # decides it the same way, so always; asked here otherwise.
            dark = g.dark_mode
            ahead = _taken(chain, lambda: None)
            if ahead is None or ahead[0] != dark:
                ahead = (dark,) + self._found_card(screen, g, dark)
            found, again = ahead[1], ahead[2]
            if not found['sure']:
                finder_said = 'not sure: %s' % found['why']
            elif again is None:
                finder_said = 'the card it found starts inside the drawn box'
            else:
                # A found read whose payout sits against the found top was
                # emptied by money_is_clipped in _read_box, and has no payout
                # for rescue_refused to take.
                refused = rescue_refused(got['parsed'] if dd_journey is None else dd_journey,
                                         again['parsed'], again['text'])
                if refused is None and dd_journey is not None \
                        and not OP.stops_line(again['text'] or ''):
                    refused = 'no stops line in it'
                # A DoorDash sheet refused leaves the raise below to try: the
                # sheet's walk sees no hairline, so a card stacked above on the
                # same sheet is in its crop (two dollar figures, refused) while
                # the box raised 0.09 reaches DoorDash's own payout first. A
                # card found by its button bar refused stands, as it did.
                dd_sheet_refused = refused is not None and found['why'] == CF.DD_SHEET
                if refused is None:
                    got = again
                    crop_from = 'found'
                    rescued = 1
                else:
                    finder_said = 'read the card found above the box and refused it: %s' % refused
        else:
            # The box's read stood: the finder's answer is nobody's.
            _drop(chain)

        # A DOORDASH STOPS CARD TALLER THAN THE BOX, WHEN THE FINDER CANNOT
        # SAY WHERE IT STARTS (the owner's snaps of 31 Oct).
        #
        # DoorDash's card with its stores listed ("$14.10 incl. tips / 3 stops
        # (8.7 mi) · 33 min / <store> / <its door> / ... / Customer dropoff",
        # testcards.dd_stores_screen) is a full-width sheet under a map that
        # fills the top half of the screen, so its payout sits higher than an
        # Uber card's, and the box drawn round an Uber card cut it: the reads
        # came back with "$21.35" flush on the crop's top (money_is_clipped,
        # so parse('') and "pay at the box edge — not trusted"), or starting
        # at "3 stops (8.7 mi) - 33 min" (the journey, no payout). The finder
        # above was never sure of it: its full-width red Accept pill, two reds
        # with the countdown, is "not solid" to it on the rendered card and
        # was "not set in a card" on the rig's frames; and the clipped read,
        # parse('') with no journey, never asked it. (Both are answered above
        # now — cardfind's DD_SHEET, asked for the clipped read too — and this
        # is what is left when the finder still cannot say: the sheet's top
        # lost in glare or a shadow, or a sheet whose crop it refused.)
        #
        # So for THIS card only — a read through a drawn card box that names a
        # stops line (OP.stops_line, "N stops (X mi)", DoorDash's own and
        # nobody else's) and has no payout, whose journey is read (the box's,
        # or for a clipped read the clipped text's: the half-shaved figure is
        # never what is kept, only the journey under it) — the box is read
        # again raised by RAISE_STEPS of the screen, its bottom where it was,
        # and kept under every rule a found card is: its own money_is_clipped
        # (in _read_box), rescue_refused against the journey the box read (no
        # journey figure moved, one dollar figure, printed as a card prints
        # it), and a stops line in its own text. Not after the finder was sure
        # of a card by its button bar and its read was refused: that answer
        # stands. (After DoorDash's sheet was refused, yes: see above.) Said as cropFrom
        # 'found' — a payout off a crop the driver did not draw, "pay ?" on
        # the panel and the amber outline — with `rescuedBy` 'raised'.
        #
        # What it costs: one read of the raised crop on such a card's read
        # that would otherwise show no payout, two when the first raise still
        # finds none; nothing on any other read (one regex search of the box's
        # text). Measured in rpi/README.md, under "A DoorDash stops card
        # taller than the card box".
        # (A read kept through the remembered crop says how that crop was first
        # found: it is the same crop, and `cardBox` beside it says it was
        # remembered rather than found again.)
        rescued_by = (memo['by'] if card_box_used else 'finder') if rescued else None
        # ...and what the raise cost this read, in ms, when it was made: every
        # raised read of it, kept or refused, from the first raise to the
        # last answer. None on a read that never raised. On the Pi the cost
        # above is an ESTIMATE; this is the measurement, carried on `ms` as
        # 'raise' to scan_pi's health tally, which says how many reads paid
        # it and their median (Health.add: "2 raised +1180ms median").
        raise_ms = None
        if (g.card_finder and not g.whole and not rescued and room_above(g.roi)
                and (dd_sheet_refused
                     or not (finder_said or '').startswith('read the card found'))):
            # The box's read, unchanged when nothing was rescued above.
            held_to = dd_journey
            raise_from = time.perf_counter()
            # Every raised box up front, so the next can be read on a spare
            # core while this one is (_SPARE_WORKERS): the 0.18 read is
            # taken only when the 0.09 one found no payout, exactly as when
            # it was read after it, and dropped otherwise. The 3 Nov pair
            # that both found nothing cost one read's wait, not two.
            boxes = []
            for step in (RAISE_STEPS if held_to is not None else ()):
                top = max(0.0, float(g.roi[1]) - step)
                # (clamped where it is made, so `crop` on the reading is the
                # box read: clamp_box.)
                boxes.append((step, top, clamp_box([float(g.roi[0]), top, float(g.roi[2]),
                                                    float(g.roi[1]) + float(g.roi[3]) - top])))
                if top <= 0.0:
                    break
            dark = g.dark_mode
            ahead = None
            for i, (step, top, raised) in enumerate(boxes):
                this, ahead = ahead, None
                if i + 1 < len(boxes):
                    nxt = boxes[i + 1][2]
                    ahead = _ahead(lambda b=nxt: self._read_box(screen, b, g, dark=dark))
                again = _taken(this, lambda b=raised: self._read_box(screen, b, g, dark=dark))
                if again['parsed']['pay'] is None:
                    finder_said = ('raised the box %.2f and still no payout%s'
                                   % (step, ' (clipped)' if again['clipped'] else ''))
                    if top <= 0.0:
                        break
                    continue
                refused = rescue_refused(held_to, again['parsed'], again['text'])
                if refused is None and not OP.stops_line(again['text'] or ''):
                    refused = 'no stops line in it'
                if refused is None:
                    got = again
                    crop_from = 'found'
                    rescued = 1
                    rescued_by = 'raised'
                    finder_said = None
                else:
                    finder_said = 'raised the box %.2f and refused it: %s' % (step, refused)
                break
            _drop(ahead)
            if held_to is not None:
                raise_ms = (time.perf_counter() - raise_from) * 1000
        t4 = time.perf_counter()
        text, parsed, clipped = got['text'], got['parsed'], got['clipped']
        prepped, fitted = got['prepped'], got['fitted']
        # UBER'S NAVIGATION BANNER, read the right way up (NAV_BANNER_*).
        # Only on a whole-screen read the words of which are the navigation,
        # light theme: the banner is the one dark band at its top.
        banner = banner_ms = None
        if g.whole and not got['dark'] and got.get('skipped') is None \
                and OP.screen_type(text or '')['screen'] == 'uber.nav':
            banner_from = time.perf_counter()
            banner = read_nav_banner(screen)
            banner_ms = (time.perf_counter() - banner_from) * 1000

        # No rate here. There was one — `OP.rate(parsed, self.settings)`, off a
        # copy of the settings block the Scanner was handed at startup — and
        # nothing read it: scan_pi's digest() prices the MERGED reading off the
        # live config and overwrites `out['rate']` before any consumer looks,
        # and no other caller of look/read ever asked for it. It was a second
        # settings object with no reader, which is the shape of a fault waiting
        # for its first change: a cost per mile set from a screen reaches one
        # copy, and the other goes on disagreeing about the driver's money in
        # the same process. Pricing belongs to the caller that knows the
        # settings in force now.

        return {
            'parsed': parsed,
            'locked': self.locked,
            'text': text,
            # Why a read was unsatisfying, for whoever has to explain it later.
            'clipped': clipped,
            # Carried out rather than counted in place: settle() adds them up on
            # one thread. See there.
            'dropped': 1 if clipped else 0,
            'recovered': got['recovered'],
            # Whether the payout came from a card found above the drawn card
            # box rather than from the box (see above), and so which crop this
            # was: 'found' for that card, 'drawn' for everything else — the
            # drawn card box, a ⌖ read's whole screen box, and the centred crop
            # a detected screen is read through alike. The panel, a Snap's
            # reader.json and the health tally all say it from here.
            'rescued': rescued,
            'cropFrom': crop_from,
            # The navigation banner's own words (read_nav_banner), or None
            # when this read did not read one. Apart from `text`: nothing
            # that prices or types the screen reads it, only the sighting
            # (OP.nav_banner, scan_pi.sighting_stops).
            'banner': banner,
            # ...and which way a 'found' crop was found: 'finder' (cardfind,
            # by the card's shape) or 'raised' (the drawn box raised over a
            # DoorDash stops card, raise_journey); None for 'drawn'.
            'rescuedBy': rescued_by,
            # ...and 'kept' when this read's payout came off the crop the last
            # rescue of this card found, read first and kept (CARD_BOX_FOR) —
            # the box, the finder and the raise never asked; else None. When
            # that crop was tried and refused, why, as `cardBoxSaid` (the read
            # is then the box's and the chain's, exactly as without it).
            'cardBox': card_box_used,
            'cardBoxSaid': card_box_said,
            # ...and, when the finder was asked and the read is still the
            # box's, why: its own `why` when it was not sure, or the reason
            # the read of the card it found was refused. None when it was not
            # asked or its read was kept.
            'finder': finder_said,
            # 'dark' when the crop had nothing bright enough in it to be text
            # and was never handed to tesseract (DARK_SKIP_BELOW), else None;
            # and `peak`, the crop's bright end that decided it, either way.
            # A skipped read is otherwise an empty one: parse(''), text ''.
            'skipped': got.get('skipped'),
            'peak': got.get('peak'),
            'crop': list(got['crop']),
            # The exact picture the reader was given, so a caller can measure how
            # bright it was and whether it was rippling.
            'card': prepped,
            # ...and the same card BEFORE preprocess() touched it.
            #
            # `card` above is contrast-stretched, thresholded and sometimes
            # inverted — a picture of a page, and the end of a decision chain
            # rather than the input to one. Every question about how to read
            # these cards better is a question about what preprocess() should
            # have done, and that cannot be asked of its own output. This is the
            # greyscale card as it came off the warp, which is where a different
            # threshold, a different scale or a different psm would start.
            'fitted': fitted,
            'ms': {
                'warp': (t1 - t0) * 1000,
                'prep': first['prep'],
                'ocr': first['ocr'],
                # The finder and the found card's read, when there were any.
                'find': (t4 - t3) * 1000,
                # ...of which the raised box's reads (see raise_ms above), or
                # None when the box was not raised.
                'raise': raise_ms,
                # ...and the read of the remembered crop, kept or refused, or
                # None when there was none to try: inside `total`, ahead of the
                # box's read when refused, in place of it when kept.
                'cardBox': card_box_ms,
                # ...and the navigation banner's read, or None (not in
                # `total`, which ends with the card's own reads).
                'banner': banner_ms,
                'total': (t4 - t0) * 1000,
                # ...and of `total`, what this read's engine calls spent
                # waiting for a slot (OCR_SLOTS): 0 when none waited. The
                # links it took from a spare thread are waited for in `find`.
                'slot': slot_waited() - slot0,
            },
        }

    def _found_card(self, screen, g, dark):
        """(the finder's answer, the read of the card it found or None).

        None when it is not sure, or sure of a card that starts inside the
        drawn box (TALLER): the two answers on which _look reads nothing."""
        found = CF.find_card(screen, g.roi)
        if found['sure'] and found.get('box'):
            # The finder's box clamped before it is compared or read
            # (clamp_box): a card it is sure of runs to the screen's edge.
            found = dict(found, box=clamp_box(found['box']))
        if not found['sure'] or found['box'][1] >= float(g.roi[1]) - TALLER:
            return found, None
        got = self._read_box(screen, found['box'], g, dark=dark)
        # ...and once more with its light evened out (even_light), when that
        # read gave no payout and was not refused for one at the crop's edge:
        # a second chance, never a second opinion. Read first as it always
        # was, so every found read that gave a payout gives the same one.
        if got['parsed'].get('pay') is None and not got.get('clipped') \
                and not got.get('skipped'):
            again = self._read_box(screen, found['box'], g, dark=dark, flatten=True)
            if again['parsed'].get('pay') is not None:
                return found, again
        return found, got

    def _finder_ahead(self, screen, g, was):
        """_found_card, asked on a spare core while the box is being read:
        (the polarity the box's read will decide, found, again), or None
        when the box's read will be left unread as dark (and so never asks).

        The polarity is the box read's own, decided here the way _read_box
        decides it — the same crop, fitted the same way, `was` the hint it
        is handed — because the found card is read the way up the box was."""
        fitted = to_grey(fit_for_ocr(crop(screen, g.crop_box), g.ocr_height))
        if g.skip_dark and bright_end(fitted) < DARK_SKIP_BELOW:
            return None
        dark = is_dark_mode(fitted, was=was)
        return (dark,) + self._found_card(screen, g, dark)

    def _read_box(self, screen, box, g, dark=None, flatten=False):
        """Read one crop of the warped screen: the drawn box, or a found card.

        ONE helper for both, so a crop the finder chose is fitted, read, given
        its second look and tested for a clipped payout exactly as the drawn
        box is — two copies of this chain would be two chances for a fix to
        reach one of them. `dark` is the polarity to read with; None decides it
        from this crop, with the geometry's last answer as the hint.
        """
        t0 = time.perf_counter()
        fitted = to_grey(fit_for_ocr(crop(screen, box), g.ocr_height))
        # Nothing bright enough in it to be text: reported exactly as a read
        # that found nothing — parse('') — and said as `skipped`, so the loop
        # counts it apart. The polarity is not decided off noise: the last
        # answer stands. `prepped` is the crop as it is, for the callers that
        # measure banding off it. See DARK_SKIP_BELOW.
        peak = bright_end(fitted)
        if g.skip_dark and peak < DARK_SKIP_BELOW:
            t1 = time.perf_counter()
            return {'fitted': fitted, 'dark': g.dark_mode if dark is None else dark,
                    'prepped': fitted, 'text': '', 'lines': [],
                    'parsed': OP.parse(''), 'recovered': 0, 'clipped': False,
                    'crop': list(box), 'skipped': 'dark', 'peak': peak,
                    'ms': {'prep': (t1 - t0) * 1000, 'ocr': 0.0}}
        if dark is None:
            dark = is_dark_mode(fitted, was=g.dark_mode)
        prepped = preprocess(fitted, dark=dark, flatten=flatten)
        t1 = time.perf_counter()
        # Asked for its layout as well as its text, at no extra cost, because
        # where the payout landed is the only way to tell a crop that read
        # nothing from a crop that read half of something.
        text, lines = ocr_lines(prepped, self.config)
        parsed = OP.parse(text)

        # A journey but no money is the one failure worth paying to re-read.
        # It means the card was in front of the reader and legible — the times
        # and distances came back — and only the single field the whole rig
        # exists for went missing, which is what psm 6 does to a payout set much
        # larger than the text around it. Reading it again under RECOVER_CONFIG
        # costs about 200ms and only ever on a read that was otherwise going to
        # report nothing, so no working read pays for it.
        #
        # The retry has to win on its own merits: it is taken only if it finds a
        # payout AND still agrees about the journey. A second opinion that also
        # rewrites the minutes is not a recovered payout, it is a different
        # reading, and there is nothing here to say which of the two is right.
        #
        # `deliverBy` on both counts, because a delivery card has no minutes at
        # all. Gated on minutes alone this whole block was dead code for one of
        # the three card shapes the rig reads: over 591 delivery reads it fired
        # ZERO times, against 10% of ride reads and 13% of shop reads. Widened,
        # it fires on 3.7% of delivery reads and recovered the payout on 8 of
        # them, every one correct, with no wrong read introduced.
        #
        # `is not None`, not truthiness. `deliverBy` is minutes since midnight,
        # so a card saying "Deliver by 12:00 AM" carries 0 — which is falsey,
        # and would have left the block dead through the one hour it is most
        # likely to be read. This rig is driven past midnight.
        #
        # And the agreement check gets `deliverBy` too, which is not tidiness.
        # Its job, per the paragraph above, is that a second opinion which also
        # rewrites the journey is a different reading rather than a recovered
        # payout. On a ride card it pins the two numbers the rate is made of. On
        # a delivery card `minutes` is None on BOTH sides — degenerate on 591 of
        # 591 reads — so `miles` alone was carrying it, and on 2 of the 22
        # firings miles was None on both sides as well: nothing at all anchoring
        # it. Meanwhile the number that actually divides the payout on this card
        # shape is the deadline, and that was the one field left free to move.
        # A retry shifting 7:15 PM to 9:15 PM turns $49.79/hr into $13.80/hr;
        # shifting it to 6:45 PM turns it into a confident $143/hr ACCEPT. It
        # costs nothing to close: all 8 real recoveries agreed on the deadline
        # already, so the stricter check rejects none of them.
        recovered = 0
        if worth_a_second_look(parsed):
            again, again_lines = ocr_lines(prepped, RECOVER_CONFIG)
            second = OP.parse(again)
            if second_look_agrees(parsed, second):
                text, lines, parsed = again, again_lines, second
                recovered = 1
        t2 = time.perf_counter()

        # A payout hard against the cut edge is half a number, and half a
        # number still reads as a number: a "4.95" rating with its top shaved
        # became a $45.00 offer in testing. Nothing is re-fitted over it any
        # more — the crop is derived and has nowhere better to go — so the
        # answer is simply to report nothing. A missed offer costs one fare; a
        # phantom $45 one costs an hour driving it.
        clipped = money_is_clipped(lines, prepped.shape[0])
        if clipped:
            parsed = OP.parse('')
        return {'fitted': fitted, 'dark': dark, 'prepped': prepped, 'text': text,
                'lines': lines, 'parsed': parsed, 'recovered': recovered,
                'clipped': clipped, 'crop': list(box), 'skipped': None, 'peak': peak,
                'ms': {'prep': (t1 - t0) * 1000, 'ocr': (t2 - t1) * 1000}}

    # What two frames must agree on to lock: everything the verdict is worked
    # out from. It was (pay, minutes, miles). On a delivery card minutes is
    # None on every frame and the duration is the DEADLINE; on a shop card the
    # ITEM COUNT adds the shopping time. So two frames that disagreed on both
    # agreed here and locked, and `locked` is what clears unsure_payout and
    # lets the voice speak (scan_pi.py). scan.js measured the hole on the
    # phone: one card read twice, 7:15 PM / 6 items against 9:15 PM / 8
    # items, verdicts of $58.97/hr and $7.69/hr, and closed it with these
    # five; second_look_agrees above pinned the deadline for the same reason.
    # The Pi's lock was the one left (the review of 20 Dec 2026). .get():
    # a hand-built reading in a suite may carry neither.
    @staticmethod
    def _signature(parsed):
        return (parsed['pay'], parsed['minutes'], parsed['miles'],
                parsed.get('deliverBy'), parsed.get('items'))

    def _consider(self, parsed):
        if not parsed['complete']:
            self._agree = 0
            self._sig = None
            self.locked = False
            return
        sig = self._signature(parsed)
        self._agree = self._agree + 1 if sig == self._sig else 1
        self._sig = sig
        self.locked = self._agree >= self.agree_to_lock
        self.last = parsed

    def _carries_lock(self, parsed):
        """Whether one frame of a settled batch may say it is confirmed: the
        lock stands, and the frame is the locked reading, or an incomplete
        read of the locked payout (or of none)."""
        if not self.locked or self._sig is None:
            return False
        if parsed.get('complete'):
            return self._signature(parsed) == self._sig
        pay = parsed.get('pay')
        return pay is None or pay == self._sig[0]

    # There was a `feed(frame)` here — gate, then read — and nothing called it.
    # The loop in scan_pi.py does the two steps itself, because between them it
    # has work to do that a convenience wrapper cannot hold: it re-finds the
    # phone's corners, converts them to sensor coordinates, and decides whether
    # the card is the same one it was already watching. So `feed` was a second
    # answer to a question already answered, kept alive by one test.
    #
    # A wrong second answer, at that. It called `should_read(frame)` with no
    # scale, and the scale is what confines the motion gate to the phone; without
    # it the gate measures the whole picture and fires on a hand moving past the
    # windscreen. Anyone who found it and used it would have got a scanner that
    # read on the wrong frames, in a method whose name says it is the normal way
    # in. Deleted rather than fixed: the loop is the way in.
