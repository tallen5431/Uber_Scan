"""Tests for the parts of the pipeline that decide *where* and *how big* to read.

    python3 rpi/test_pipeline.py

The OCR engine itself is not exercised here — these are the geometric decisions
around it, which are the ones that fail silently — except in the last block,
a card taller than the drawn card box, where what is held is what a read does
with what the engine makes of a rendered card. A crop in the wrong place
reports "no offer" on a screen with an offer on it, and reports it confidently.
"""

import inspect
import os
import sys

import numpy as np

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import cv2

import pipeline as PL

ok = bad = 0


def eq(name, got, want):
    global ok, bad
    good = got == want or (isinstance(want, float) and isinstance(got, (int, float))
                           and got is not None and abs(got - want) < 0.005)
    if good:
        ok += 1
    else:
        bad += 1
        print('FAIL  %s: got %r want %r' % (name, got, want))


def ok_(name, cond):
    eq(name, bool(cond), True)


def line(text, top, height=30, left=20, right=400):
    return {'text': text, 'top': top, 'bottom': top + height, 'left': left, 'right': right}


# --- fit_for_ocr: the single biggest accuracy lever ------------------------
small = np.zeros((450, 300, 3), np.uint8)
eq('a short card is scaled up', PL.fit_for_ocr(small, 900).shape[0], 900)
eq('...keeping its aspect', PL.fit_for_ocr(small, 900).shape[1], 600)
eq('a tall one is left alone', PL.fit_for_ocr(np.zeros((1200, 300, 3), np.uint8), 900).shape[0], 1200)
eq('and it can be switched off', PL.fit_for_ocr(small, 0).shape[0], 450)
eq('an exactly-sized card is untouched',
   PL.fit_for_ocr(np.zeros((900, 300, 3), np.uint8), 900).shape[0], 900)

# --- the crop is derived, not learned --------------------------------------
# It used to fit itself to wherever the payout landed, and it could not
# converge: a rig logged sixteen moves in eighteen minutes because an UberX
# card and a Shop & Deliver card are genuinely different heights, so every fit
# was correct for the card in front of it and wrong for the next one. Now it
# comes from two things that need no history — how much of the quad is card,
# and that the card is aimed at the middle.
half = PL.centred_roi(0.5)
eq('a half-card quad gets the card plus slack', round(half[3], 3), 0.5 + PL.CROP_SLACK)
eq('...centred', round(half[1], 3), round((1.0 - half[3]) / 2.0, 3))
eq('...spanning the full width', (half[0], half[2]), (0.0, 1.0))

ok_('a bigger card gets a bigger box', PL.centred_roi(0.7)[3] > PL.centred_roi(0.5)[3])
eq('and a quad that is nearly all card is read whole', PL.centred_roi(0.85)[3], 1.0)
eq('...starting at the top, since there is nowhere to centre it',
   PL.centred_roi(0.85)[1], 0.0)
ok_('a box never leaves the quad',
    all(0.0 <= PL.centred_roi(s)[1] and PL.centred_roi(s)[1] + PL.centred_roi(s)[3] <= 1.0001
        for s in (0.3, 0.5, 0.62, 0.8, 0.95, 1.0)))

# The same input twice is the same box: nothing accumulates, so there is
# nothing to drift. This is the property the old fitting could not have.
#
# Asked with OTHER calls in between, which is the whole of the property. It was
# `eq(..., centred_roi(0.64), centred_roi(0.64))` — a pure function called twice
# in a row and compared to itself, which is true of a function that accumulates
# as readily as of one that does not. Mutating centred_roi to widen with the
# history of shares it had seen left that version passing.
_before = PL.centred_roi(0.64)
for _share in (0.35, 0.9, 0.5, 0.64, 0.2, 1.0):
    PL.centred_roi(_share)
eq('it is a function of the geometry and nothing else',
   PL.centred_roi(0.64), _before)

# --- money_is_clipped: the guard that stops a phantom payout ---------------
# The only guard left that can throw a reading away, and the one that has to be:
# half a payout still reads as a payout, and a "4.95" rating with its top shaved
# became a $45.00 offer.
card_text = [line('Shop & Deliver', 520), line('$7.09', 570, 70),
             line('6 items (6 units)', 680), line('34 min (3.6 mi) total', 730),
             line('Dollar General', 790), line('Accept', 860)]
eq('a payout with room above it is fine', PL.money_is_clipped(card_text, 1000), False)
ok_('one flush against the top edge is not',
    PL.money_is_clipped([line('$45.00', 2), line('34 min (3.6 mi)', 90)], 1000))
eq('no money means nothing to clip',
   PL.money_is_clipped([line('34 min (3.6 mi) total', 4)], 1000), False)
eq('no lines at all is not a clip', PL.money_is_clipped([], 1000), False)

# --- crop ------------------------------------------------------------------
img = np.zeros((1000, 400, 3), np.uint8)
eq('crop takes the requested slice', PL.crop(img, [0.0, 0.5, 1.0, 0.5]).shape[0], 500)
eq('crop clamps past the edge', PL.crop(img, [0.0, 0.8, 1.0, 0.9]).shape[0], 200)
eq('no roi is the whole image', PL.crop(img, None).shape[0], 1000)


# --- detection: the frame-filling guard, at both scales --------------------
def phone_frame(w, h, x, y, W=1200, H=900):
    f = np.full((H, W, 3), 22, np.uint8)
    f[y:y + h, x:x + w] = 240
    return f


ok_('a phone in a dark frame is found',
    PL.detect_screen_quad(phone_frame(300, 620, 400, 140)) is not None)
ok_('...on a thumbnail too',
    PL.detect_screen_quad(phone_frame(300, 620, 400, 140), work_width=PL.DETECT_WIDTH) is not None)
eq('a frame that is all screen is refused',
   PL.detect_screen_quad(np.full((900, 1200, 3), 240, np.uint8)), None)
eq('...on a thumbnail too',
   PL.detect_screen_quad(np.full((900, 1200, 3), 240, np.uint8), work_width=PL.DETECT_WIDTH), None)
eq('a speck is not a screen', PL.detect_screen_quad(phone_frame(30, 60, 400, 140)), None)

# --- and it prefers the middle of the frame to the biggest bright thing -----
# "Biggest" is a guess about the scene, and it is wrong whenever something in
# the car is brighter and larger than the phone: a lit dashboard panel, a
# window at dusk, a passenger's screen. Aiming the card at the middle is a
# thing a driver can actually do, so it is better evidence than size.
# The phone straddles the middle of the frame (1200x900, so 600,450); the
# panel is bigger and brighter and does not.
distracted = phone_frame(300, 620, 450, 140)
distracted[60:840, 30:410] = 250
found = PL.detect_screen_quad(distracted)
ok_('something is found', found is not None)
ok_('and it is the phone, not the bigger panel', found[:, 0].min() > 420)
ok_('...on a thumbnail too',
    PL.detect_screen_quad(distracted, work_width=PL.DETECT_WIDTH)[:, 0].min() > 420)

# Failing that, size is still the fallback — an off-centre phone is better than
# no phone.
off = phone_frame(300, 620, 60, 140)
ok_('a phone nowhere near the middle is still found', PL.detect_screen_quad(off) is not None)

# --- a windscreen at sunset, which is not a dark car ------------------------
# Everything above assumes the phone is the bright thing in a dim cabin. Driving
# into the sun it is the dimmest bright thing in the frame: the sky is blown out,
# the glass is blown out and the bonnet is a mirror. Otsu splits light from dark
# whatever it is given, so it answered with one blob covering four fifths of the
# picture, the frame-shaped guard threw that away, and the rig reported "screen
# not visible" with the offer plainly in view.
#
# The screen here is built the way a real one looks — a grey map panel above a
# white offer card — because that is what makes it hard. A threshold high enough
# to lose the sky is very nearly high enough to lose the map too, and if it does,
# what gets locked on is the card rather than the screen.
SCREEN_TOP, SCREEN_HEIGHT = 270, 600


def windscreen(W=1200, H=900):
    f = np.full((H, W, 3), 26, np.uint8)             # dark dash
    f[0:int(H * 0.26)] = 247                         # sky, blown out
    f[int(H * 0.26):int(H * 0.39)] = 196             # hazy glass
    f[int(H * 0.39):int(H * 0.49)] = 168             # bonnet reflection
    x, w = 470, 260
    y, h = SCREEN_TOP, SCREEN_HEIGHT
    f[y:y + h, x:x + w] = 233                        # the map panel: grey
    f[y + h // 2:y + h, x:x + w] = 255               # the offer card: white
    return f


# The share of blown-out sky is chosen so the 70th percentile of this frame lands
# at 247 — above the map's 233. That is not a contrivance, it is the case the low
# rungs exist for: at that cut the map is gone and the only thing left of the
# phone is the white card, so the detector locks onto the card and every fraction
# measured against the quad is measured against the wrong rectangle.
for name, quad in (('at full size', PL.detect_screen_quad(windscreen())),
                   ('on a thumbnail, which is the path the loop takes',
                    PL.detect_screen_quad(windscreen(), work_width=PL.DETECT_WIDTH))):
    ok_('a phone against a blown-out windscreen is found %s' % name, quad is not None)
    if quad is None:
        continue
    tall = quad[:, 1].max() - quad[:, 1].min()
    wide = quad[:, 0].max() - quad[:, 0].min()
    ok_('...and it is the screen, not the white card on it %s' % name,
        tall > SCREEN_HEIGHT * 0.9)
    ok_('...nor the sky above it %s' % name, quad[:, 1].min() > SCREEN_TOP * 0.8)
    ok_('...and it is phone-shaped %s' % name, tall > wide)

# The bonnet and the strip of sky are both wider than they are tall, and both are
# brighter than the card. Shape is what rules them out, so state it directly.
band = np.full((900, 1200, 3), 20, np.uint8)
band[300:520, 40:1160] = 250
eq('a bright horizontal band is not a phone', PL.detect_screen_quad(band), None)

# --- a phone in dark mode, which is not a bright thing at all ---------------
# The brightness search assumes the screen is the bright object in a dim cabin.
# A dark-mode offer card does not merely break that, it *straddles* it: the map
# above the sheet renders around grey 44 and the sheet itself around 19, so with
# a car interior anywhere between them no single threshold can hold both halves
# of one screen. What came back was not "no screen", which would at least be
# honest — it was the map, at the full width of the phone and 47% of its height,
# on every check. The crop is a fraction of the corners, so the reader was then
# handed a piece of a map and the offer was never looked at.
def phone_in_two_tones(top_tone, card_tone, cabin, W=1200, H=900):
    """A screen whose upper half and lower half sit either side of the cabin."""
    f = np.full((H, W, 3), cabin, np.uint8)
    x, y, w, h = 470, 100, 260, 700
    f[y:y + h, x:x + w] = top_tone                       # the map
    f[y + int(h * 0.48):y + h, x:x + w] = card_tone      # the offer sheet
    # text on the sheet, which is the only bright thing on a dark card
    for i in range(5):
        r = y + int(h * 0.56) + i * 24
        f[r:r + 8, x + 20:x + w - 20] = 245
    return f, (x, y, w, h)


for cabin in (8, 30, 55, 90):
    frame, (px, py, pw, ph) = phone_in_two_tones(44, 19, cabin)
    quad = PL.detect_screen_quad(frame)
    ok_('a dark-mode screen is found at all, cabin %d' % cabin, quad is not None)
    if quad is None:
        continue
    tall = quad[:, 1].max() - quad[:, 1].min()
    ok_('...and it is the whole screen, not the map on top of it, cabin %d' % cabin,
        tall > ph * 0.8)
    ok_('...on a thumbnail too, cabin %d' % cabin,
        PL.detect_screen_quad(frame, work_width=PL.DETECT_WIDTH) is not None)

# The two searches disagreeing must not cost the case that already worked: a
# plain lit phone on a dark ground is still found, and a frame with no darker
# surround is still refused rather than "found" frame-sized.
ok_('an ordinary lit phone is still found',
    PL.detect_screen_quad(phone_frame(300, 620, 400, 140)) is not None)
eq('a frame that is all screen is still refused',
   PL.detect_screen_quad(np.full((900, 1200, 3), 240, np.uint8)), None)

# ...and the second search must not run away with the phone's *body*.
# A phone sits in a case, in a cradle, and the case is as unlike the upholstery
# as the screen is — so the difference search finds the whole handset while the
# brightness search finds the screen exactly. The case is taller, and on height
# alone it won every time: measured on a screen at 240x619 inside a case at
# 306x766, detection went from the screen to the case, 25% too tall and 28% too
# wide, with every crop fraction downstream then measured off plastic. What
# separates the two is not size, it is that a screen has writing on it.
def phone_in_a_case(case_tone=18, seat=95, case=(447, 87, 306, 766)):
    f = np.full((900, 1200, 3), seat, np.uint8)
    cx, cy, cw, ch = case
    f[cy:cy + ch, cx:cx + cw] = case_tone
    x, y, w, h = 480, 151, 240, 619
    f[y:y + h, x:x + w] = 238
    for i in range(6):
        t = y + int(h * (0.52 + i * 0.07))
        f[t:t + 7, x + 16:x + w - 16] = 60
    return f


for name, frame in (('a black case', phone_in_a_case()),
                    ('a thick cradle', phone_in_a_case(case=(430, 60, 340, 820))),
                    ('dark upholstery', phone_in_a_case(seat=35)),
                    ('a bright cabin', phone_in_a_case(seat=180))):
    quad = PL.detect_screen_quad(frame)
    ok_('a phone in %s is found' % name, quad is not None)
    if quad is None:
        continue
    tall = quad[:, 1].max() - quad[:, 1].min()
    ok_('...and it is the screen, not the handset, in %s' % name, tall < 619 * 1.1)
    ok_('...and not a piece of the screen either, in %s' % name, tall > 619 * 0.9)

# The rule that tells them apart, stated on its own: what one answer adds to the
# other has to have ink in it.
gray = cv2.cvtColor(phone_in_a_case(), cv2.COLOR_BGR2GRAY)
gray = cv2.GaussianBlur(gray, (7, 7), 0)
kern = cv2.getStructuringElement(cv2.MORPH_RECT, (13, 13))
screen_c = PL._brighter_than_the_car(gray, kern, gray.shape, 0.05, 0.90)
body_c = PL._different_from_the_car(gray, kern, gray.shape, 0.05, 0.90)
ok_('the two searches really do disagree here', screen_c is not None and body_c is not None)
if screen_c is not None and body_c is not None:
    ok_('...with the body taller enough to have won on height alone',
        PL._height(body_c) >= PL._height(screen_c) * PL.MATERIALLY_TALLER)
    ok_('...but blank, so it does not win',
        PL._writing_in_the_difference(gray, body_c, screen_c) < PL.INK_SHARE)

# --- and the reader has to know which way up the ink is ---------------------
# Tesseract runs with tessedit_do_invert=0, which switches off its own
# white-on-black retry. That is a sound trade only while preprocess() hands it
# dark text on a light card every time, and a phone in dark mode breaks that
# premise silently — the reader returned 'Ee y Piece ek te | So | - - ee ee' and
# the offer was never seen.
light_card = np.full((400, 300), 245, np.uint8)
light_card[100:130, 40:260] = 20
dark_card = cv2.bitwise_not(light_card)
ok_('a light card is not called dark mode', not PL.is_dark_mode(light_card))
ok_('a dark card is', PL.is_dark_mode(dark_card))
# Both come out of preprocess the same way up, which is the whole point.
eq('preprocess leaves a light card alone',
   bool(PL.preprocess(light_card).mean() > 128), True)
eq('...and turns a dark one over to match',
   bool(PL.preprocess(dark_card).mean() > 128), True)

# The decision is relative to the card's own range, not to a fixed level, and
# that is not a detail: inverting a light card does not degrade the reading, it
# destroys it, and a badly underexposed light card is exactly what a fixed level
# gets wrong.
starved = (light_card.astype(np.float32) * 0.32).astype(np.uint8)
ok_('a badly underexposed light card is still light mode', not PL.is_dark_mode(starved))
ok_('...and its median really is below the halfway point',
    float(np.median(starved)) < 128.0)
# ...and the mirror image: a dark card the gain has pushed up is still dark mode.
lifted = np.clip(dark_card.astype(np.float32) * 2.4, 0, 255).astype(np.uint8)
ok_('a gain-pushed dark card is still dark mode', PL.is_dark_mode(lifted))

# ...and it must not change its mind frame to frame, because the frames either
# side of a change get subtracted from one another. Two frames of one still
# picture judged opposite ways score 200.7 on banding_score against 0.7 for two
# judged alike, where 4.0 already means "rippling" — and exposure is chosen by
# ranking candidates on exactly that number, so one flip inside a candidate's
# three frames condemns the right exposure and writes another to config.json.
halves = np.zeros((400, 240), np.uint8)
halves[:200] = 20
halves[200:] = 250
rng = np.random.RandomState(9)
verdicts = []
for _ in range(40):
    noisy = np.clip(halves.astype(np.float32) + rng.normal(0, 3, halves.shape),
                    0, 255).astype(np.uint8)
    verdicts.append(PL.is_dark_mode(noisy))
ok_('a picture that is genuinely half and half is not decidable', len(set(verdicts)) == 2)
held = []
was = None
for _ in range(40):
    noisy = np.clip(halves.astype(np.float32) + rng.normal(0, 3, halves.shape),
                    0, 255).astype(np.uint8)
    was = PL.is_dark_mode(noisy, was=was)
    held.append(was)
eq('...so with a previous answer to hold onto it never changes its mind',
   len(set(held)), 1)
# The hysteresis must not make it stubborn about a card that really is the other
# way round — a phone whose theme changed between offers has to be followed.
eq('a real light card overrides a remembered dark one',
   PL.is_dark_mode(light_card, was=True), False)
eq('...and a real dark card overrides a remembered light one',
   PL.is_dark_mode(dark_card, was=False), True)

# preprocess takes the answer when it is given one, so a batch of frames being
# compared with each other are all turned the same way up.
eq('preprocess obeys an explicit polarity',
   bool(PL.preprocess(light_card, dark=True).mean() < 128), True)
eq('...in both directions',
   bool(PL.preprocess(dark_card, dark=False).mean() < 128), True)

# --- the Scanner prices nothing ---------------------------------------------
# It was handed the settings block at startup and priced every read off that
# copy, and scan_pi's digest() overwrote the rate with its own, off the live
# config, before anything read it. A copy with no reader decides nothing until
# the day a change reaches one of the two and not the other — which a cost per
# mile set from a screen is. One settings object in the process, owned by the
# caller that prices.
eq('the Scanner takes no settings of its own',
   'settings' in inspect.signature(PL.Scanner.__init__).parameters, False)
_priced = PL.Scanner(quad=None, card_height=900, ocr_height=900).read(
    np.full((480, 640, 3), 255, np.uint8), now=1.0)
eq('...and a read carries no rate for digest() to overwrite',
   'rate' in _priced, False)

# --- read height: warp once, at the size the reader wants ------------------
sc = PL.Scanner(quad=None, card_height=900, ocr_height=900)
eq('a half-card quad warps to double', sc.read_height, 1800)
eq('so the crop needs no scaling at all',
   PL.fit_for_ocr(np.zeros((900, 400, 3), np.uint8), 900).shape[0], 900)
eq('no upscaling asked for, no adjustment',
   PL.Scanner(quad=None, card_height=900, ocr_height=0).read_height, 900)

# Text size must not depend on how much slack the crop carries — that is the
# whole reason it comes from card_share and not from the box. Widening the crop
# would otherwise shrink the warp, and the card would come out smaller than
# before: keeping more of it and reading less of it.
tight = PL.Scanner(quad=None, roi=[0.02, 0.48, 0.96, 0.50], card_height=900, ocr_height=900)
roomy = PL.Scanner(quad=None, roi=[0.0, 0.40, 1.0, 0.60], card_height=900, ocr_height=900)
eq('a roomier crop reads at the same scale', roomy.read_height, tight.read_height)
ok_('...and that scale is bigger than the screen', roomy.read_height > 900)
roomy.roi = [0.0, 0.20, 1.0, 0.80]
eq('however roomy it gets', roomy.read_height, tight.read_height)

# A quad that is nearly all card asks for the least warping, and one that is a
# sliver of card must not ask for a warp nothing can afford.
mostly = PL.Scanner(quad=None, card_height=900, ocr_height=900)
mostly.card_share = 0.9
ok_('a mostly-card quad warps least', mostly.read_height < tight.read_height)
runaway = PL.Scanner(quad=None, card_height=900, ocr_height=4800)
runaway.card_share = 0.5
eq('and the warp cannot run away', runaway.read_height, PL.MAX_READ_HEIGHT)

# --- knowing the screen runs off the frame ---------------------------------
# Reported, not refused. Backing off far enough to fit a whole phone into a 4:3
# frame puts the card at the floor, and the resolution is the thing that makes
# any of this work — so this says which edges, and the callers decide.
SHAPE = (1748, 2328)
spilling = [[548, 0], [1844, 0], [1792, 1746], [592, 1746]]
eq('a screen off two edges is spotted', PL.touches_edge(spilling, SHAPE), ['top', 'bottom'])

inside = [[548, 200], [1844, 200], [1792, 1500], [592, 1500]]
eq('a screen with room around it is fine', PL.touches_edge(inside, SHAPE), [])
eq('off the left', PL.touches_edge([[2, 200], [900, 200], [900, 1500], [2, 1500]], SHAPE),
   ['left'])
eq('off the right',
   PL.touches_edge([[1400, 200], [2326, 200], [2326, 1500], [1400, 1500]], SHAPE), ['right'])
eq('cornered', PL.touches_edge([[0, 0], [2327, 0], [2327, 1747], [0, 1747]], SHAPE),
   ['top', 'bottom', 'left', 'right'])
# Just inside the margin still counts — a screen a pixel from the edge is
# almost certainly continuing past it.
ok_('a hair off the edge counts',
    'top' in PL.touches_edge([[548, 8], [1844, 8], [1792, 1500], [592, 1500]], SHAPE))

# --- and measuring a card on a screen that does ----------------------------
# The number the whole mount is aimed by. Measured down the screen it saturates
# the moment the screen is taller than the frame — past that, moving the camera
# closer cannot make it go up, so it would sit under the "good" mark forever on
# exactly the mount worth having.
import calibrate as CAL                                        # noqa: E402


def screen_quad(width, height, x=600, y=200):
    return np.array([[x, y], [x + width, y], [x + width, y + height], [x, y + height]],
                    dtype=np.float32)


REAL_ASPECT = 2.15                        # what an actual phone is, 19.5:9


def phone_at(width, shape=SHAPE, aspect=REAL_ASPECT):
    """The quad a phone of this width leaves, clipped by the frame if it must.

    Built rather than declared, because a clipped screen cannot be any shape
    you like: the visible part can never be more elongated than the whole
    phone, so the obvious fixture (a fixed height, a shrinking width) is a
    phone that does not exist.
    """
    frame_h, frame_w = shape[:2]
    height = width * aspect
    top = max(0.0, (frame_h - height) / 2.0)
    bottom = min(float(frame_h), top + height)
    x = (frame_w - width) / 2.0
    return np.array([[x, top], [x + width, top], [x + width, bottom], [x, bottom]],
                    dtype=np.float32), height


whole_screen, _ = phone_at(700)
eq('an unclipped screen is measured down it',
   CAL.card_source_pixels(whole_screen, SHAPE), int(round(700 * REAL_ASPECT * PL.CARD_SHARE)))
eq('...and with no frame to check, always',
   CAL.card_source_pixels(whole_screen), int(round(700 * REAL_ASPECT * PL.CARD_SHARE)))
eq('an unclipped screen is not guessed at', PL.touches_edge(whole_screen, SHAPE), [])

# The same phone, moved closer until it runs off the top and bottom. Its
# visible height is the frame's now and says nothing about the phone, but its
# width still does.
mounts = [(w, phone_at(w)) for w in (900, 1050, 1200, 1400)]
ok_('these are the mounts being tested', all(PL.touches_edge(q, SHAPE) == ['top', 'bottom']
                                             for _, (q, _) in mounts))
read = [CAL.card_source_pixels(q, SHAPE) for _, (q, _) in mounts]
ok_('a clipped screen keeps growing as it gets closer',
    all(a < b for a, b in zip(read, read[1:])))
eq('...measured across it', read[0], int(round(900 * CAL.PHONE_ASPECT * PL.CARD_SHARE)))

# Erring low is the point: a floor that flatters the mount is not a floor.
ok_('and never over-reports the real card',
    all(px <= int(round(h * PL.CARD_SHARE)) + 1 for px, (_, (_, h)) in zip(read, mounts)))

# --- how much of the quad the card is, which is not CARD_SHARE --------------
# The same measurement, asked the other way, and the one that decides how tall
# to warp. Get it wrong and nothing looks wrong: the picture is just bigger
# than the reader can use, gets shrunk back to fit the pixel ceiling, and the
# text ends up smaller than it started.
eq('an unclipped quad is a whole screen',
   round(PL.card_share_of_quad(whole_screen, SHAPE), 3), PL.CARD_SHARE)
eq('...and with no frame to check, always',
   round(PL.card_share_of_quad(whole_screen), 3), PL.CARD_SHARE)

clipped_quad, clipped_h = phone_at(1400)
ok_('a clipped quad is mostly card', PL.card_share_of_quad(clipped_quad, SHAPE) > 0.7)
# It is the card over the *quad*, so it has to match what is really there. The
# quad of a clipped phone is the frame's full height.
truth = clipped_h * PL.CARD_SHARE / float(SHAPE[0])
ok_('...to within the aspect it had to assume',
    abs(PL.card_share_of_quad(clipped_quad, SHAPE) - truth) < 0.12)
ok_('never below the whole-screen assumption, which is the safe answer',
    all(PL.card_share_of_quad(q, SHAPE) >= PL.CARD_SHARE
        for q, _ in (phone_at(w) for w in (300, 700, 900, 1200, 1600))))
ok_('and never above all of it',
    all(PL.card_share_of_quad(q, SHAPE) <= 1.0
        for q, _ in (phone_at(w) for w in (300, 700, 900, 1200, 1600))))

# The point of the number: the reader gets a picture sized for the card.
their_quad = np.array([[393, 0], [1750, 0], [1740, 1695], [383, 1687]], dtype=np.float32)
sc = PL.Scanner(quad=their_quad, roi=[0.0, 0.10, 1.0, 0.86], card_height=900)
eq('untold, a quad is assumed to be a whole screen', sc.read_height, 1800)
sc.card_share = PL.card_share_of_quad(their_quad, SHAPE)
ok_('told otherwise, the warp comes down to suit', 1000 < sc.read_height < 1300)
ok_('...which is where the pixels went', sc.read_height < 1800 * 0.7)

# --- and the crop follows the same measurement ------------------------------
# The two consumers of card_share have to agree, or the reader is handed a box
# and a scale that describe different cards.
derived = PL.Scanner(quad=their_quad, card_height=900)
derived.card_share = sc.card_share
box = derived.crop_box
ok_('the crop holds the card the warp was sized for',
    box[3] >= min(1.0, sc.card_share))
ok_('...with slack for the aim being imperfect', box[3] >= min(1.0, sc.card_share + 0.1))
eq('a mount this close reads its whole visible screen', box[3], 1.0)

# On a mount far enough back to see the whole phone, it really is a crop.
plain = PL.Scanner(quad=None, card_height=900)
ok_('a whole screen in frame gets a real crop', plain.crop_box[3] < 1.0)
ok_('...still holding the card', plain.crop_box[3] > PL.CARD_SHARE)
ok_('...and centred on it', abs(plain.crop_box[1] - (1 - plain.crop_box[3]) / 2) < 0.001)

# An explicit box wins, for anyone who wants to pin one.
eq('a given crop is used as given',
   PL.Scanner(quad=None, roi=[0.0, 0.3, 1.0, 0.4]).crop_box, [0.0, 0.3, 1.0, 0.4])

# --- the reader's picture is bounded ---------------------------------------
# Height alone does not bound pixels: a wide quad warped to 1800 came out
# 1336px across on a real rig, nearly twice a normal card, and reads went from
# 0.6s to 1.4s.
wide = PL.fit_for_ocr(np.zeros((1080, 1336, 3), np.uint8), 900)
ok_('an outsized card is trimmed', wide.shape[0] * wide.shape[1] <= PL.MAX_OCR_PIXELS)
ok_('...keeping its aspect', abs(wide.shape[1] / float(wide.shape[0]) - 1336 / 1080.0) < 0.02)
normal = PL.fit_for_ocr(np.zeros((450, 397, 3), np.uint8), 900)
eq('a normal card is untouched by the cap', normal.shape[0], 900)
ok_('...and is well inside it', normal.shape[0] * normal.shape[1] < PL.MAX_OCR_PIXELS)

# --- resize_height goes both ways ------------------------------------------
eq('resize up', PL.resize_height(np.zeros((450, 300, 3), np.uint8), 900).shape[:2], (900, 600))
eq('resize down', PL.resize_height(np.zeros((1800, 600, 3), np.uint8), 900).shape[:2], (900, 300))
eq('resize to the same is a no-op',
   PL.resize_height(np.zeros((900, 300, 3), np.uint8), 900).shape[:2], (900, 300))
eq('resize to nothing is refused',
   PL.resize_height(np.zeros((900, 300, 3), np.uint8), 0).shape[:2], (900, 300))

# --- money still has to come with a journey --------------------------------
# A driving screen shows the day's earnings: money, no journey. The crop no
# longer moves for anything, so this can no longer walk it onto the wrong half
# of the screen — but the reading must still not be reported as an offer.
offer = [line('Shop & Deliver', 520), line('$7.09', 570, 70),
         line('34 min (3.6 mi) total', 730), line('Accept', 860)]
furniture = [line('Today', 120), line('$142.60', 180, 70), line('12 trips', 300)]
import offer_parser as OP2                                    # noqa: E402
ok_('an offer parses as one', OP2.parse(' '.join(l['text'] for l in offer))['complete'])
ok_('...and a screen of earnings does not',
    not OP2.parse(' '.join(l['text'] for l in furniture))['complete'])

# --- staging the image for tesseract ---------------------------------------
staged = PL.stage_for_ocr(np.zeros((900, 400), np.uint8))
ok_('an image is staged to a path', isinstance(staged, str) and staged.endswith('.pgm'))
ok_('...that exists', os.path.exists(staged))
ok_('colour is accepted too', isinstance(PL.stage_for_ocr(np.zeros((90, 40, 3), np.uint8)), str))
eq('and it is reused, not multiplied',
   PL.stage_for_ocr(np.zeros((90, 40), np.uint8)), staged)
back = cv2.imread(staged, cv2.IMREAD_GRAYSCALE)
eq('the staged image survives the round trip', back.shape, (90, 40))

# --- the live view, which no longer costs a sensor frame -------------------
# A preview is a 480px thumbnail of a car interior with a box drawn on it, and
# it was being made by copying twelve megabytes of sensor and throwing 99% of it
# away, up to fourteen times a second. The preview stream is already in hand and
# already about the right size — but the corners are stored in capture
# coordinates, so the box only lands in the right place if they come down by the
# same ratio. Getting that wrong would draw a wandering outline on a rig whose
# tracking was perfectly fine, so the two paths are compared directly.
sensor = np.full((1748, 2328, 3), 30, np.uint8)
sensor[300:1500, 700:1400] = 220
small = cv2.cvtColor(cv2.resize(sensor, (640, 480), interpolation=cv2.INTER_AREA),
                     cv2.COLOR_BGR2GRAY)
sensor_quad = np.float32([[700, 300], [1400, 300], [1400, 1500], [700, 1500]])
preview_scale = np.float32([2328 / 640.0, 1748 / 480.0])

from_sensor = PL.snapshot(sensor, sensor_quad, [0, 0.2, 1, 0.6], width=480)
from_preview = PL.snapshot(cv2.cvtColor(small, cv2.COLOR_GRAY2BGR),
                           sensor_quad / preview_scale, [0, 0.2, 1, 0.6],
                           width=480, warp_card=False)
eq('both paths make the same size of picture', from_preview.shape, from_sensor.shape)


def green_box(view):
    """Where the outline was drawn, as (x0, x1, y0, y1)."""
    g = (view[:, :, 1].astype(int)
         - np.maximum(view[:, :, 0], view[:, :, 2]).astype(int)) > 40
    ys, xs = np.nonzero(g)
    return xs.min(), xs.max(), ys.min(), ys.max()


ok_('the preview draws its outline in the same place as the sensor would',
    all(abs(a - b) <= 1 for a, b in zip(green_box(from_preview), green_box(from_sensor))))
# ...and it does not invent an inset. The inset is the one part of this picture
# anybody reads detail from, so a soft one warped out of a 640px preview looks
# exactly like a focus problem that is not there.
ok_('the sensor path insets the card it warped', from_sensor[-20:, -20:].std() > 0)
inset = from_preview[-40:, -40:]
ok_('the preview path leaves the inset off until a real read has made one',
    inset.std() < 1.0)
# But it will show one it is *given*, since that came from the reader.
card = np.full((900, 600), 200, np.uint8)
card[100:200] = 20
with_card = PL.snapshot(cv2.cvtColor(small, cv2.COLOR_GRAY2BGR),
                        sensor_quad / preview_scale, [0, 0.2, 1, 0.6],
                        width=480, card=card, warp_card=False)
ok_("...but does show the reader's own picture when there is one",
    with_card[-40:, -40:].std() > 1.0)

# --- the other live view: the phone's screen, to be read through -----------
# The scene view exists to answer "is it pointed at the right thing?" and is
# built for that: shrunk to 480px with the corners drawn on. It cannot also be
# the picture somebody reads the phone through — the phone is about a fifth of
# the frame, so it lands in roughly 120x200 of those pixels, and no amount of
# enlarging the <img> puts detail back that the file never held.
scene_phone = sensor_quad * (480.0 / 2328)
eq('the phone is barely a hundred pixels wide inside the scene view',
   int(scene_phone[:, 0].max() - scene_phone[:, 0].min()), 144)

flat = PL.screen_view(sensor, sensor_quad, 1000)
eq('the phone view is exactly the height asked for', flat.shape[0], 1000)
eq('...and keeps the screen\'s own shape', flat.shape[1],
   int(round(1000 * (1400 - 700) / float(1500 - 300))))
ok_('...which is five times the phone the scene view holds',
    flat.shape[1] > 4 * (scene_phone[:, 0].max() - scene_phone[:, 0].min()))

# Colour, even off the luma preview, because the caller composites nothing onto
# it and the page displays it as-is — a two-dimensional array is not a picture
# a browser can be handed.
eq('a colour frame stays colour', flat.ndim, 3)
grey = PL.screen_view(small, sensor_quad / preview_scale, 400)
eq('a luma frame comes back as a picture rather than a plane', grey.ndim, 3)

# Not cropped to the reading box. That box is deliberately the part of the
# screen a *price* lives in; the Accept button is outside it on every card shape
# here, and a view with no button in it is not one a phone can be driven from.
whole = PL.warp(sensor, sensor_quad, 1000)
eq('the phone view is the whole screen', flat.shape, whole.shape)
boxed = PL.crop(whole, [0, 0.2, 1, 0.6])
ok_("...and the reader's own picture is a slice of it, which is why this is "
    'not that', boxed.shape[0] < whole.shape[0] * 0.7)

# Nothing to flatten is None rather than a picture of nothing, so the caller can
# fall back to the scene — which is the view that shows *why* there is no phone
# in this one.
# `ok_(... is None)` rather than `eq(..., None)`: comparing an ndarray to None
# is elementwise, and the array of booleans that comes back raises rather than
# being false. A refusal check written the obvious way crashes when the refusal
# stops happening, which reads as a broken test rather than a caught fault.
ok_('no corners, no phone view', PL.screen_view(sensor, None, 1000) is None)
ok_('...nor a zero height', PL.screen_view(sensor, sensor_quad, 0) is None)
ok_('...nor corners that are not four points',
    PL.screen_view(sensor, np.float32([[0, 0], [1, 1]]), 1000) is None)
ok_('...nor corners with a NaN in them',
    PL.screen_view(sensor, np.float32([[np.nan, 0], [1400, 300],
                                       [1400, 1500], [700, 1500]]), 1000) is None)
# Corners that have wandered clean off the frame warp to a picture of the black
# outside it, and the tracker can produce those between a phone being moved and
# the recovery noticing — which is exactly when somebody is looking.
ok_('...nor corners entirely off the left of the frame',
    PL.screen_view(sensor, sensor_quad - np.float32([4000, 0]), 1000) is None)
ok_('...nor corners entirely below it',
    PL.screen_view(sensor, sensor_quad + np.float32([0, 4000]), 1000) is None)

# --- the live picture, written where a server may be reading it ------------
import tempfile                                               # noqa: E402

shot = os.path.join(tempfile.gettempdir(), 'uberscan-test-frame.jpg')
eq('a frame is written', PL.write_jpeg(shot, np.full((60, 80, 3), 128, np.uint8)), None)
ok_('...and is a readable jpeg', cv2.imread(shot) is not None)
eq('...at the size given', cv2.imread(shot).shape[:2], (60, 80))
ok_('no half-written file is left behind', not os.path.exists(shot + '.part'))
# A failure is reported, not raised: this runs on a timer and the scanner has
# better things to do than die because it could not draw a picture.
eq('an unwritable path reports rather than raises',
   type(PL.write_jpeg('/nonexistent-dir/x.jpg', np.zeros((4, 4, 3), np.uint8))), str)
os.remove(shot)

# --- the log has to be worth pasting ---------------------------------------
import scan_pi as SP                                          # noqa: E402

eq('a crop reads as a box', SP._fmt_roi([0.0, 0.4, 1.0, 0.6]), '[0.00 0.40 1.00 0.60]')
eq('and no crop says so', SP._fmt_roi(None), 'whole screen')

h = SP.Health()
eq('nothing to report before anything happens', h.report(1000.0, None, tight), None)
for i in range(5):
    h.add({'ms': {'total': 200.0 + i}, 'clipped': i == 4},
          {'complete': i < 3, 'pay': 7.09 if i < 4 else None})
eq('counted the reads', h.reads, 5)
eq('counted the complete ones', h.complete, 3)
eq('counted the ones with no payout', h.no_pay, 1)
eq('counted the clipped ones', h.clipped, 1)
# The window starts at the first report, not at import, so the clock it is
# judged against is always the caller's.
eq('too soon to summarise', h.report(1000.0, None, tight), None)
eq('still counting', h.reads, 5)
h.report(1000.0 + SP.HEALTH_EVERY + 1, None, tight)
eq('summarising clears the window', h.reads, 0)
ok_('but not the running totals', h.relocks == 0)

# --- a pin has to be asked for, not inherited ------------------------------
# The crop is placed per read. A box in the config pins it instead, which is
# the escape hatch — but the key it is read from must be one nothing inherits.
# Every config.json written before the crop became derived carries an `roi`,
# and honouring those silently disabled the placement: [0,0,1,1] (harmless but
# slow), [0,0.40,1,0.60], and [0.02,0.48,0.96,0.50] — the old tight crop, which
# lost the payout on 13 of 42 test cards.
pinned = PL.Scanner(quad=None, roi=[0.0, 0.30, 1.0, 0.40])
eq('an explicit box is used as given', pinned.crop_box, [0.0, 0.30, 1.0, 0.40])
free = PL.Scanner(quad=None)
ok_('and without one the crop is placed', free.crop_box != [0.0, 0.30, 1.0, 0.40])
eq('...from the measured geometry', free.crop_box, PL.centred_roi(PL.CARD_SHARE))

# The three boxes older versions wrote, each fed in as a config would feed it.
# None of them may reach the Scanner from the `roi` key any more.
import scan_pi as SP2                                          # noqa: E402
for legacy in ([0.0, 0.0, 1.0, 1.0], [0.0, 0.40, 1.0, 0.60], [0.02, 0.48, 0.96, 0.50]):
    cfg = {'roi': legacy}
    eq('a config carrying %s pins nothing' % (legacy,), cfg.get('cropBox'), None)
    eq('...and the scanner built from it places its own crop',
       PL.Scanner(quad=None, roi=cfg.get('cropBox')).crop_box,
       PL.centred_roi(PL.CARD_SHARE))

# --- one bad frame is a log line, not a dead scanner ------------------------
import io                                                      # noqa: E402
import contextlib                                              # noqa: E402
buf = io.StringIO()
with contextlib.redirect_stdout(buf):
    for _ in range(50):
        SP2._read_failed(RuntimeError('tesseract died'))
    SP2._read_failed(ValueError('degenerate quad'))
said = [l for l in buf.getvalue().splitlines() if l.strip()]
eq('repeats of one fault are said once', len(said), 2)
ok_('and the fault is named', 'tesseract died' in said[0])

# --- reading two frames at once -------------------------------------------
# A verdict needs two reads that agree, and that confirmation earns its keep:
# over rippling, soft, glared and dim frames a single read claiming a whole
# offer was wrong 1 time in 36, and two agreeing were wrong none. So it is not
# the checking that gets shortened, only the waiting — the two reads happen at
# the same time instead of one after the other.
pair = PL.Scanner(quad=None, roi=[0.0, 0.0, 1.0, 1.0], card_height=200, ocr_height=0)
blank = np.full((200, 300, 3), 255, np.uint8)
outs = pair.read_many([blank, blank], now=1.0)
eq('one reading per frame', len(outs), 2)
eq('a single frame still works', len(pair.read_many([blank], now=2.0)), 1)

# The agreement counter is the whole point of the confirmation, so it must be
# applied per frame and in order — the same evidence, however it was gathered.
seq = PL.Scanner(quad=None, roi=[0.0, 0.0, 1.0, 1.0], card_height=200, ocr_height=0)
seq.agree_to_lock = 2
for parsed in ({'complete': True, 'pay': 7.09, 'minutes': 34.0, 'miles': 3.6},) * 2:
    seq._consider(parsed)
ok_('two agreeing readings lock', seq.locked)
alone = PL.Scanner(quad=None)
alone.agree_to_lock = 2
alone._consider({'complete': True, 'pay': 7.09, 'minutes': 34.0, 'miles': 3.6})
ok_('...and one on its own does not', not alone.locked)
alone._consider({'complete': True, 'pay': 9.99, 'minutes': 34.0, 'miles': 3.6})
ok_('nor do two that disagree', not alone.locked)
# ...and the deadline and the item count are two of the figures: a delivery
# card has no minutes, so two frames that read 7:15 PM and 9:15 PM agreed on
# everything this compared and locked a verdict no two frames agreed on (the
# review of 20 Dec 2026; scan.js's twin measured $58.97/hr against $7.69/hr).
for name, a, b in (('deadline', {'deliverBy': 1155}, {'deliverBy': 1275}),
                   ('item count', {'deliverBy': 1155, 'items': 6}, {'deliverBy': 1155, 'items': 8})):
    dd = PL.Scanner(quad=None)
    dd.agree_to_lock = 2
    dd._consider(dict({'complete': True, 'pay': 18.5, 'minutes': None, 'miles': 4.2}, **a))
    dd._consider(dict({'complete': True, 'pay': 18.5, 'minutes': None, 'miles': 4.2}, **b))
    ok_('two frames that disagree on the %s do not lock' % name, not dd.locked)
    dd._consider(dict({'complete': True, 'pay': 18.5, 'minutes': None, 'miles': 4.2}, **b))
    ok_('...and two that agree on it do', dd.locked)
    ok_('...and a frame with the other %s does not carry the lock' % name,
        not dd._carries_lock(dict({'complete': True, 'pay': 18.5, 'minutes': None, 'miles': 4.2}, **a)))

# The reported lock has to be the state *after* this reading is counted, or the
# read that locks reports itself as unlocked — and that is the read the spoken
# verdict waits for.
one = PL.Scanner(quad=None, roi=[0.0, 0.0, 1.0, 1.0], card_height=200, ocr_height=0)
one._sig = (7.09, 34.0, 3.6, None, None)
one._agree = 1
out = one.read(blank, now=3.0)
eq('the reported lock is current', out['locked'], one.locked)

# A ⌖ press reads the whole screen box — the card AND the map or planner round
# it — and that reading is kept out of the offer, the verdict and the journal.
# It must be kept out of the agreement counter too, which is what the verdict
# and the journal are gated on: it is not one of the two card reads, in either
# direction.
CARD_1605 = {'complete': True, 'pay': 16.05, 'minutes': 23.0, 'miles': 8.4}
NAV_SCREEN = {'complete': False, 'pay': None, 'minutes': 12.0, 'miles': None}


def reading(parsed):
    return {'parsed': dict(parsed), 'dropped': 0, 'recovered': 0, 'rescued': 0}


ahead = PL.Scanner(quad=None, card_height=200, ocr_height=0)
ahead.settle([reading(CARD_1605)], ahead.geometry(whole=True))
eq('a whole-screen read does not confirm the card read after it',
   ahead.settle([reading(CARD_1605)], ahead.geometry())[0]['locked'], False)
kept = PL.Scanner(quad=None, card_height=200, ocr_height=0)
kept.settle([reading(CARD_1605), reading(CARD_1605)], kept.geometry())
kept.settle([reading(NAV_SCREEN)], kept.geometry(whole=True))
eq('...nor unlock a card that was confirmed',
   kept.settle([reading(CARD_1605)], kept.geometry())[0]['locked'], True)

# --- a read taken beside the loop, against frozen corners -------------------
# The read now runs on a thread while the loop that holds the camera keeps
# going, and that loop moves the corners. So a read is a pure function of the
# frames and a Geometry taken when they were captured, and what it measures is
# folded back afterwards by whoever owns the Scanner.
geo = PL.Scanner(quad=None, roi=[0.0, 0.0, 1.0, 1.0], card_height=200, ocr_height=0)
snap = geo.geometry()
eq('the snapshot carries the crop', list(snap.crop_box), [0.0, 0.0, 1.0, 1.0])
eq('...and the warp height', snap.read_height, geo.read_height)
snap.card_share = 0.9
eq('...and changing it does not reach back into the Scanner', geo.card_share,
   PL.CARD_SHARE)

# Moving the corners mid-read must not change the read in flight: the frame was
# captured against the corners that came with it.
moving = PL.Scanner(quad=None, roi=[0.0, 0.0, 1.0, 1.0], card_height=200, ocr_height=0)
held = moving.geometry()
looked = moving.look_many([blank], now=4.0, geom=held)
moving.roi = [0.1, 0.1, 0.5, 0.5]                 # the loop, while that ran
eq('a reading is one per frame however it was taken', len(looked), 1)
eq('...taken against the crop it was handed', looked[0]['crop'], [0.0, 0.0, 1.0, 1.0])

# What a read measures is only accepted if the geometry it measured against is
# still in use. A driver can draw a box on the live view during the second a
# read takes, and folding a stale measurement over the top of that would undo
# half of what the button did.
drawn = PL.Scanner(quad=None, card_height=200, ocr_height=0)
stale = drawn.geometry()
stale.card_share = 0.42                            # as if measured mid-read
drawn.roi = [0.0, 0.0, 1.0, 1.0]                   # the driver, meanwhile
drawn.fixed_card_share = 1.0
drawn.card_share = 1.0
drawn.settle([{'parsed': {'complete': False}, 'dropped': 0, 'recovered': 0, 'rescued': 0}], stale)
eq('a box drawn during a read survives the read landing', drawn.card_share, 1.0)
eq('...and so does the crop it pinned', drawn.roi, [0.0, 0.0, 1.0, 1.0])

# With nothing moved, the measurement is exactly what the next read should use.
steady = PL.Scanner(quad=None, card_height=200, ocr_height=0)
fresh = steady.geometry()
fresh.card_share = 0.42
fresh.dark_mode = True
steady.settle([{'parsed': {'complete': False}, 'dropped': 0, 'recovered': 0, 'rescued': 0}], fresh)
eq('an undisturbed measurement is kept', steady.card_share, 0.42)
eq('...along with which way up the ink was', steady.dark_mode, True)

# ...and corners that merely drifted are not "somebody moved it". The tracker
# eases 35% toward its candidate every 0.4s and allocates a fresh array each
# time, so refusing the measurement on that would refuse it on nearly every
# read while tracking is on.
eased = PL.Scanner(quad=[[0, 0], [10, 0], [10, 20], [0, 20]], card_height=200,
                   ocr_height=0)
drifted = eased.geometry()
drifted.card_share = 0.37
eased.quad = np.asarray([[1, 0], [11, 0], [11, 20], [1, 20]], dtype=np.float32)
eased.settle([{'parsed': {'complete': False}, 'dropped': 0, 'recovered': 0, 'rescued': 0}], drifted)
eq('corners easing along does not throw the measurement away',
   eased.card_share, 0.37)

# The counters are per read and added up on one thread, so two frames read at
# once cannot lose an increment between them.
counted = PL.Scanner(quad=None, card_height=200, ocr_height=0)
counted.settle([{'parsed': {'complete': False}, 'dropped': 1, 'recovered': 0, 'rescued': 0},
                {'parsed': {'complete': False}, 'dropped': 1, 'recovered': 1, 'rescued': 1}])
eq('both dropped frames are counted', counted.dropped, 2)
eq('...and the recovered payout', counted.recovered, 1)
eq('...and the payout read off a card found above the box', counted.rescued, 1)

# --- a box drawn by hand reads what is inside it ---------------------------
#
# The whole point of letting a driver draw the box is the case where nothing
# automatic works, so this is checked against a frame the detector gives up on:
# a card on a dark background with no phone-shaped bright region to find. What
# the driver drew has to be read exactly, which means the crop pinned to all of
# it and the quad counted as all card — treat it as half a screen, the way a
# detected quad is, and the derived crop takes 15% off the top, which is where
# the payout is.
import cropbox as CX

W, H = 2328, 1748
scene = np.full((H, W, 3), 18, np.uint8)
cx0, cy0, cx1, cy1 = 300, 700, 1500, 1300
cv2.rectangle(scene, (cx0, cy0), (cx1, cy1), (245, 245, 245), -1)
cv2.putText(scene, '$7.09', (cx0 + 40, cy0 + 180), cv2.FONT_HERSHEY_SIMPLEX, 4.0, (10, 10, 10), 9)
cv2.putText(scene, '34 min (3.6 mi)', (cx0 + 40, cy0 + 380), cv2.FONT_HERSHEY_SIMPLEX, 2.0, (10, 10, 10), 5)
cv2.putText(scene, 'Deliver to Main St', (cx0 + 40, cy0 + 520), cv2.FONT_HERSHEY_SIMPLEX, 1.4, (60, 60, 60), 3)

eq('the detector finds nothing here, which is why the box exists',
   PL.detect_screen_quad(scene), None)

drawn = CX.parse_request({'box': [cx0 / float(W), cy0 / float(H),
                                  (cx1 - cx0) / float(W), (cy1 - cy0) / float(H)]})
hand = PL.Scanner(quad=np.array(CX.in_pixels(drawn, (W, H)), dtype=np.float32),
                  roi=CX.PIN_WHOLE, card_height=900, card_share=1.0)
read = hand.read(scene)['parsed']
eq('the payout inside a hand-drawn box is read', read['pay'], 7.09)
eq('...with the time', read['minutes'], 34.0)
eq('...and the distance', read['miles'], 3.6)
eq('the crop is all of what was drawn', hand.crop_box, CX.PIN_WHOLE)
eq('and the warp is the height the reader wants, not twice it',
   hand.read_height, 900)

# The same corners taken for a screen rather than a card: this is what the
# hand-drawn path must not do, and it is not a small difference.
as_screen = PL.Scanner(quad=np.array(CX.in_pixels(drawn, (W, H)), dtype=np.float32),
                       roi=None, card_height=900)
eq('treated as half a screen it reads nothing at all',
   as_screen.read(scene)['parsed']['pay'], None)
eq('...because the derived crop cuts the top off', [round(v, 2) for v in as_screen.crop_box],
   [0.0, 0.15, 1.0, 0.7])

# --- the motion gate still gates ------------------------------------------
sc = PL.Scanner(quad=None, roi=None)
still = np.full((480, 640), 100, np.uint8)
sc.should_read(still)
sc.should_read(still)
ok_('a still picture is settled', sc.settled)
moved = np.full((480, 640), 200, np.uint8)
sc.should_read(moved)
ok_('a changed one is not', not sc.settled)

# --- the gate has to watch the phone, not the cabin -------------------------
#
# The gate's statistic is a mean over every pixel it is handed, so whatever is
# not phone divides the signal down. On this rig the phone is about a quarter of
# the frame and the rest is a dark cabin that does not change between frames.
#
# The consequence is not a late read. `card_on_screen` stays false, so neither
# the resample burst nor the verify beat can fire either — the card is never
# read at all — and it bites hardest in dark mode, which is when this rig is
# driven: one real shift ran from half past eight at night until half past two.
import testcards as TC2                                        # noqa: E402

CAP = (2328, 1748)
GATE_SCALE = (CAP[0] / 640.0, CAP[1] / 480.0)


def cabin(card, share=0.33, w=640, h=480):
    """A rendered phone on a mount, in a dark cabin, at a given framing."""
    frame = np.full((h, w, 3), 28, np.uint8)
    cv2.rectangle(frame, (0, int(h * 0.55)), (w, h), (52, 48, 44), -1)
    pw = int(w * share)
    ph = int(pw * 16 / 9)
    if ph > int(h * 0.92):
        ph = int(h * 0.92)
        pw = int(ph * 9 / 16)
    frame[(h - ph) // 2:(h - ph) // 2 + ph, (w - pw) // 2:(w - pw) // 2 + pw] = \
        cv2.resize(card, (pw, ph), interpolation=cv2.INTER_AREA)
    x, y = (w - pw) // 2, (h - ph) // 2
    quad = np.array([[x * GATE_SCALE[0], y * GATE_SCALE[1]],
                     [(x + pw) * GATE_SCALE[0], y * GATE_SCALE[1]],
                     [(x + pw) * GATE_SCALE[0], (y + ph) * GATE_SCALE[1]],
                     [x * GATE_SCALE[0], (y + ph) * GATE_SCALE[1]]], dtype=np.float32)
    return cv2.cvtColor(frame, cv2.COLOR_BGR2GRAY), quad


def fires(before, after, quad, scale):
    sc = PL.Scanner(quad=quad)
    sc.should_read(before, scale)
    sc.should_read(after, scale)
    return sc.last_diff


# Every transition where the card genuinely changes. A payout swap on an
# otherwise identical layout is deliberately not here: it moves a few hundred
# pixels and no difference gate can see it, which is what the verify beat is
# for — asserting it would be asking the gate for something it cannot do.
wide_fired = narrow_fired = cases = 0
worst_wide = None
for share in (0.25, 0.33, 0.45):
    for pal in (TC2.LIGHT, TC2.DARK):
        for before_card, after_card in (
                (TC2.blank(), TC2.uberx_screen(pal)),
                (TC2.blank(), TC2.doordash_screen(pal)),
                (TC2.uberx_screen(pal), TC2.shop_screen(pal))):
            before, quad = cabin(before_card, share)
            after, _ = cabin(after_card, share)
            cases += 1
            wide = fires(before, after, quad, None)
            narrow = fires(before, after, quad, GATE_SCALE)
            if wide > PL.CHANGE_T:
                wide_fired += 1
            elif worst_wide is None or wide > worst_wide[0]:
                worst_wide = (wide, narrow)
            if narrow > PL.CHANGE_T:
                narrow_fired += 1

eq('the gate notices every card that arrives (%d of %d)' % (narrow_fired, cases),
   narrow_fired, cases)
# ...and the wide statistic is kept beside it, because a check that only says
# the new way works cannot say whether it was ever needed.
ok_('...where measuring the whole cabin missed %d of them'
    % (cases - wide_fired), wide_fired < cases)
if worst_wide:
    ok_('...the nearest miss scoring %.2f against a threshold of %.1f, where the'
        ' phone window scored %.2f' % (worst_wide[0], PL.CHANGE_T, worst_wide[1]),
        worst_wide[1] > PL.CHANGE_T)

# A card appearing on a dark-mode phone at the framing scan_pi documents. This
# is the case that costs an offer, so it is asserted on its own rather than
# only inside the tally above.
dark_before, dark_quad = cabin(TC2.blank(), 0.33)
dark_after, _ = cabin(TC2.uberx_screen(TC2.DARK), 0.33)
ok_('a dark-mode card arriving is below the threshold over the whole cabin',
    fires(dark_before, dark_after, dark_quad, None) <= PL.CHANGE_T)
ok_('...and above it over the phone', 
    fires(dark_before, dark_after, dark_quad, GATE_SCALE) > PL.CHANGE_T)

# An uncalibrated rig has no phone to crop to, and a caller that names no scale
# is asking for the old statistic. Both must still work rather than throwing.
no_quad = PL.Scanner(quad=None)
no_quad.should_read(dark_before, GATE_SCALE)
no_quad.should_read(dark_after, GATE_SCALE)
ok_('with no quad known the gate still measures something',
    isinstance(no_quad.last_diff, float))
eq('...and it is the whole-frame statistic, unchanged',
   round(no_quad.last_diff, 6), round(fires(dark_before, dark_after, dark_quad, None), 6))

# A quad is known and the caller named no scale. The quad is in SENSOR
# coordinates, so a crop that treated a missing scale as 1:1 would index a
# 2328-wide box into a 640-wide frame and measure a slice down one edge rather
# than the whole picture. The statistic here has to be the wide one — a caller
# that cannot say where its frame sits gets a gate that is merely blunt, not one
# watching the wrong 3% of the picture.
#
# This used to be justified by Scanner.feed(), which called should_read(frame)
# with one argument. feed() is gone — it was a second, scale-less way in that
# nothing in the loop used — but the fallback it exposed stays covered, because
# the one-argument call is still the signature and still reachable.
#
# The quad here is the rig's own calibrated one, not the synthetic one above:
# a synthetic quad centred in the frame clamps to an empty box at 1:1 and
# quad_window hands back the whole image regardless, so it cannot tell a
# working fallback from a broken one. This one starts at x=564 of 2328, which
# at 1:1 on a 640-wide preview is a 76-pixel strip down the right edge — a
# crop, and the wrong one.
REAL_QUAD = np.array([[564, 0], [1763, 0], [1762, 1717], [564, 1716]],
                     dtype=np.float32)
with_quad = PL.Scanner(quad=REAL_QUAD)
with_quad.should_read(dark_before)
with_quad.should_read(dark_after)
without_quad = PL.Scanner(quad=None)
without_quad.should_read(dark_before)
without_quad.should_read(dark_after)
eq('a caller that names no scale gets the whole frame, quad or no quad',
   round(with_quad.last_diff, 6), round(without_quad.last_diff, 6))

# ...and it must not come back at all. A gate-then-read wrapper on the Scanner
# is a trap: the only correct one has to be handed the scale, and the loop that
# has the scale also has three other things to do between the gate and the read.
ok_('there is no scale-less gate-and-read wrapper to reach for',
    not hasattr(PL.Scanner, 'feed'))

# A still picture is still still, whichever window it is measured over — the
# crop must not manufacture a change out of a frame that did not move.
quiet = PL.Scanner(quad=dark_quad)
quiet.should_read(dark_after, GATE_SCALE)
quiet.should_read(dark_after, GATE_SCALE)
ok_('an unchanged picture does not fire the gate through the window',
    quiet.last_diff <= PL.STILL_T)

# --- the second look at a card whose payout did not read ---------------------
#
# _look takes a second OCR pass in a different page-segmentation mode when the
# first found no payout. It was gated on the reading having minutes, and a
# delivery card never has any — it states a deadline instead — so the whole
# block was dead code for one of the three card shapes the rig reads. Measured
# over 591 rendered delivery reads it fired zero times, against 10% of ride
# reads and 13% of shop reads.
#
# These drive the gate expression and the agreement check directly rather than
# through the reader, because what is being asserted is which readings are
# eligible and which second opinions are acceptable — not what tesseract makes
# of any particular picture.
# The gate and the check are named functions rather than expressions buried in
# a method that needs a camera frame to reach, so these call the real thing. The
# first version of this block re-implemented the gate beside the assertions,
# which meant the only thing tying test to code was a string search for the
# source line — a mutation to the gate could not fail the behaviour, only the
# grep. A check that cannot fail on behaviour is not checking behaviour.
def _eligible(pay, minutes, deliver_by):
    return PL.worth_a_second_look(
        {'pay': pay, 'minutes': minutes, 'deliverBy': deliver_by})


ok_('a ride card with no payout gets a second look',
    _eligible(None, 23.0, None))
ok_('a delivery card with no payout gets one too',
    _eligible(None, None, 1155))
# Minutes since midnight, so a deadline of 12:00 AM is 0 — falsey, and a
# truthiness test would have left the block dead through the one hour it is
# most likely to be read. This rig is driven past midnight.
ok_('...including one due at midnight, which is deliverBy 0',
    _eligible(None, None, 0))
ok_('a reading that already has a payout is left alone',
    not _eligible(12.45, 23.0, 1155))
ok_('...and one with neither a duration nor a deadline has nothing to agree with',
    not _eligible(None, None, None))
# ...and the reader still asks. A gate that answers correctly and a reader that
# never calls it are different facts.
# In _read_box since the found-card read went through the same chain: one
# helper for the drawn box and a found card both. See Scanner._look.
_look_src = inspect.getsource(PL.Scanner._read_box)
ok_('the reader asks before taking a second look',
    'worth_a_second_look(parsed)' in _look_src)


_agrees = PL.second_look_agrees


# A delivery card's deadline is the denominator of its $/hr — rate() turns it
# into cardMinutes — so it plays exactly the role minutes plays on a ride card.
# Left out of the check, `minutes` compared None to None on every delivery read
# and `miles` alone carried it; on some readings miles was None on both sides
# too, and nothing anchored the retry at all. A second opinion that moves the
# deadline is a different reading, not a recovered payout: 7:15 PM read as
# 9:15 PM turns $49.79/hr into $13.80/hr, and as 6:45 PM into a confident
# $143/hr.
_first = {'pay': None, 'minutes': None, 'miles': 9.8, 'deliverBy': 1155}
ok_('a second look that finds the payout and agrees is taken',
    _agrees(_first, {'pay': 41.11, 'minutes': None, 'miles': 9.8, 'deliverBy': 1155}))
ok_('...one that moves the deadline is not',
    not _agrees(_first, {'pay': 41.11, 'minutes': None, 'miles': 9.8, 'deliverBy': 1275}))
ok_('...one that moves the distance is not',
    not _agrees(_first, {'pay': 41.11, 'minutes': None, 'miles': 2.1, 'deliverBy': 1155}))
ok_('...and one that finds no payout is not',
    not _agrees(_first, {'pay': None, 'minutes': None, 'miles': 9.8, 'deliverBy': 1155}))
ok_('...and asks before taking its answer',
    'second_look_agrees(parsed, second)' in _look_src)


# --- a card taller than the card box it is read through ----------------------
#
# The one block here that reads: what is being held is what Scanner._look does
# with what the reader makes of a rendered card, so the engine has to run. The
# card box is the 8 Oct one, drawn round a short "Exclusive" card; the taller
# "Early look" card's $14.48 sits across its top edge, and through the box the
# reader gets "Pit." for it and the rest of the card whole.
import testcards as TC                                        # noqa: E402
import cardfind as CF                                         # noqa: E402

# Held with nothing started ahead on a spare core (PL._SPARE_WORKERS): what
# this block holds is the chain's own decisions, read by read and in order —
# several checks count the crops read and the finder's asks, and a link
# started ahead is a read and an ask made early on another thread. The block
# after it holds that the spare cores give every one of these answers.
PL.spare_cores(False)

if TC.available():
    BOX = TC.BOX_8OCT
    WIDTH = 720

    def mounted(screen, width=WIDTH, seed=1):
        return TC.mount(screen, width, seed=seed), np.array(TC.screen_corners(width), np.float32)

    def look(screen, box=BOX, finder=True, whole=False, width=WIDTH, seed=1):
        frame, quad = mounted(screen, width, seed)
        s = PL.Scanner(quad=quad, roi=list(box), card_share=box[3], card_finder=finder)
        return s._look(frame, None, s.geometry(whole=whole))

    class Asked(object):
        """CF.find_card, counted — or answered, when `answer` is given."""

        def __init__(self, answer=None):
            self.answer, self.calls, self.real = answer, 0, CF.find_card

        def __enter__(self):
            CF.find_card = self
            return self

        def __call__(self, grey, box):
            self.calls += 1
            return self.answer(grey, box) if self.answer else self.real(grey, box)

        def __exit__(self, *exc):
            CF.find_card = self.real

    EARLY = TC.early_look_screen()
    _box = look(EARLY, finder=False)
    eq('through the drawn box alone the taller card reads its journey and no payout',
       (_box['parsed']['pay'], _box['parsed']['miles'], _box['parsed']['deliverBy']),
       (None, 8.6, 975))

    with Asked() as _asked:
        _found = look(EARLY)
    eq('a taller card puts its payout on the panel, journey and all',
       (_found['parsed']['pay'], _found['parsed']['miles'], _found['parsed']['deliverBy'],
        _found['parsed']['complete']), (14.48, 8.6, 975, True))
    eq('...said as a read through the card found, not the box drawn',
       (_found['cropFrom'], _found['rescued']), ('found', 1))
    ok_('...and the crop reported is the found card, above the drawn box (%r)'
        % (_found['crop'],),
        _found['crop'] != list(BOX) and _found['crop'][1] < BOX[1] - PL.TALLER
        and abs(_found['crop'][1] - TC.EARLY_TOP / float(TC.H)) < 0.01)
    eq('...the finder asked once for it', _asked.calls, 1)
    eq('the drawn box\'s own read reports the drawn box, and "drawn"',
       (_box['crop'], _box['cropFrom'], _box['rescued']), (list(BOX), 'drawn', 0))

    _two = look(TC.two_order_screen())
    eq('a card carrying two orders, taller again, is read the same way',
       (_two['parsed']['pay'], _two['parsed']['miles'], _two['cropFrom']),
       (18.52, 11.2, 'found'))

    # A read that found its payout is the box, as drawn: the finder is never
    # so much as asked.
    with Asked() as _asked:
        _short = look(TC.exclusive_screen())
    eq('a read that found a payout never calls the finder',
       (_short['parsed']['pay'], _asked.calls, _short['cropFrom']), (4.21, 0, 'drawn'))

    # ...nor with the finder off, whatever the read found.
    with Asked() as _asked:
        _off = look(EARLY, finder=False)
    eq('cardFinder off never calls the finder, and the payout stays lost',
       (_asked.calls, _off['parsed']['pay'], _off['cropFrom']), (0, None, 'drawn'))

    # An unsure answer changes nothing at all — even one carrying a box.
    def _unsure(grey, box):
        return {'sure': False, 'box': [0.02, 0.44, 0.95, 0.48], 'why': 'made up'}

    with Asked(_unsure):
        _u = look(EARLY)
    eq('an unsure finder changes nothing: same text, figures, crop and picture',
       (_u['text'], _u['parsed'], _u['crop'], _u['cropFrom'], _u['rescued']),
       (_box['text'], _box['parsed'], _box['crop'], 'drawn', 0))
    ok_('...the very picture the reader was given', np.array_equal(_u['fitted'], _box['fitted']))

    # A card that starts inside the drawn box, or level with it, is the card
    # the box was drawn on: not taller, and not read again.
    for _top, _what in ((BOX[1] + 0.01, 'inside the box'),
                        (BOX[1] - PL.TALLER / 2, 'level with its top')):
        def _at(grey, box, _top=_top):
            return {'sure': True, 'box': [0.025, _top, 0.95, 0.927 - _top], 'why': 'made up'}

        _reads = []
        _rb = PL.Scanner._read_box
        PL.Scanner._read_box = lambda self, *a, **k: _reads.append(a[1]) or _rb(self, *a, **k)
        try:
            with Asked(_at):
                _in = look(EARLY)
        finally:
            PL.Scanner._read_box = _rb
        eq('a card starting %s is not taller, and is not read again' % _what,
           (_in['cropFrom'], _in['parsed']['pay'], _in['text'], _reads),
           ('drawn', None, _box['text'], [list(BOX)]))

    # ⌖ reads the whole screen box already. A screen with no payout anywhere on
    # it — the journey and no money, through the whole box — is the one that
    # would otherwise ask.
    _nopay = TC.early_look_screen(pay='')
    with Asked() as _asked:
        _w = look(_nopay, whole=True)
    eq('a ⌖ read never looks for a taller card',
       (_asked.calls, _w['cropFrom']), (0, 'drawn'))
    ok_('...on a screen whose whole-box read has the journey and no payout (%r)'
        % ((_w['parsed']['pay'], _w['parsed']['deliverBy']),),
        _w['parsed']['pay'] is None and _w['parsed']['deliverBy'] is not None)

    # Uber's navigation banner, white on black at the top of the screen, which
    # the card box never sees and the whole-screen read turned to marks (the
    # owner's snaps of 12 Nov): read on its own, inverted, on a whole-screen
    # read of the navigation, and on nothing else.
    _nav = look(TC.nav_banner_screen(), whole=True)
    ok_('[banner] a whole-screen read of the navigation reads its banner (%r)'
        % (_nav['banner'],), '2716 Larkspur Ln' in (_nav['banner'] or '')
        and 'Harrowen, GA' in (_nav['banner'] or ''))
    eq('[banner] ...and the customer\'s door comes off it',
       (OP2.nav_banner(_nav['banner'], _nav['text']) or {}).get('line'),
       '2716 Larkspur Ln, Harrowen')
    ok_('[banner] ...its read timed apart from the card\'s (%r ms)' % _nav['ms']['banner'],
        isinstance(_nav['ms']['banner'], float))
    _store = look(TC.nav_banner_screen(TC.NAV_STORE, 'Next pickup'), whole=True)
    ok_('[banner] a store\'s banner is read (%r)...' % (_store['banner'],),
        '4400 Fable Pkwy' in (_store['banner'] or ''))
    eq('[banner] ...and is no customer\'s door',
       OP2.nav_banner(_store['banner'], _store['text']), None)
    eq('[banner] a card-box read of the same screen reads no banner',
       (look(TC.nav_banner_screen())['banner'],
        look(TC.nav_banner_screen())['ms']['banner']), (None, None))
    eq('[banner] ...nor a whole-screen read of a screen that is not the navigation',
       look(TC.planner_screen(), whole=True)['banner'], None)
    _plain = np.full((1100, 540), 205, np.uint8)
    eq('[banner] a light screen with no dark band at its top has no banner rows',
       PL.nav_banner_rows(_plain), None)
    _plain[60:260] = 20
    eq('[banner] ...and one with the band has them', PL.nav_banner_rows(_plain), (60, 260))
    _plain[60:260] = 205
    _plain[100:130] = 20
    eq('[banner] ...but a dark line is not a banner', PL.nav_banner_rows(_plain), None)

    # A card box drawn from the very top of the screen box has nothing above it
    # to look in, and the finder is not asked.
    _top_box = [BOX[0], 0.0, BOX[2], 1.0]
    eq('a card box from the top of the screen box has no room above it',
       (PL.room_above(_top_box), PL.room_above(BOX)), (False, True))
    with Asked() as _asked:
        _t = look(_nopay, box=_top_box)
    eq('...and no room above never asks the finder', _asked.calls, 0)
    ok_('...on a read that found the journey and no payout (%r)'
        % ((_t['parsed']['pay'], _t['parsed']['deliverBy']),),
        _t['parsed']['pay'] is None and _t['parsed']['deliverBy'] is not None)
    eq('a box with no card box drawn in it is not a card box at all',
       (PL.drawn_card_box(PL.WHOLE_SCREEN), PL.drawn_card_box(None),
        PL.room_above(list(PL.WHOLE_SCREEN))), (False, False, False))

    # The first read's polarity, not one decided again off the found crop. A
    # dark card under a shadow down its left side: the found crop on its own
    # comes out light — measured, 22 of the 183 found crops of dark cards over
    # the rendered set did — and read that way up the payout is lost.
    _shade = TC.degrade(EARLY, 'shadow', seed=0)
    _sh = look(_shade, width=640, seed=1)
    eq('a dark card in a left-hand shadow is read the way up its first read was, '
       'and its payout reaches the panel',
       (_sh['parsed']['pay'], _sh['cropFrom']), (14.48, 'found'))
    _frame, _quad = mounted(_shade, 640, 1)
    _g = PL.Scanner(quad=_quad, roi=list(BOX), card_share=BOX[3]).geometry()
    _scr = PL.warp(_frame, _quad, _g.read_height)
    _fb = CF.find_card(PL.to_grey(_scr), BOX)['box']
    ok_('...a crop that, judged on its own, would have been turned the other way up',
        PL.is_dark_mode(PL.to_grey(PL.fit_for_ocr(PL.crop(_scr, BOX), _g.ocr_height)))
        != PL.is_dark_mode(PL.to_grey(PL.fit_for_ocr(PL.crop(_scr, _fb), _g.ocr_height))))

    # A found top that runs through the payout's own top edge leaves it flush
    # against the crop: money_is_clipped applies to the found read as to the
    # drawn one, and a half-shaved figure is not taken.
    _pay_top = (TC.EARLY_TOP + 190 + 14) / float(TC.H)

    def _flush(grey, box):
        return {'sure': True, 'box': [0.025, _pay_top, 0.95, 0.927 - _pay_top],
                'why': 'made up'}

    with Asked(_flush):
        _fl = look(EARLY)
    eq('a payout flush with the found card\'s top is refused, not taken',
       (_fl['parsed']['pay'], _fl['cropFrom'], _fl['rescued']), (None, 'drawn', 0))

    # A dark card stacked above, with no button of its own: one sheet with the
    # offer, so the walk up from the Match bar runs through both, and the read
    # of both gives the UPPER card's 12 min / 3.1 mi. The box read 8.6 mi and
    # 4:15 PM, and a rescue may not move a figure the box read.
    _st = look(TC.stacked_screen())
    eq('a found card that rewrites a figure the box read is refused, and the '
       'stacked card\'s 3.1 mi never reaches the panel',
       (_st['parsed']['pay'], _st['parsed']['miles'], _st['cropFrom']), (None, 8.6, 'drawn'))

    # ...and with the box drawn under the "Est. delivery" line there is no
    # figure for the found card to be held to, so there is no rescue at all.
    LOW = [BOX[0], 0.62, BOX[2], 0.38]
    for _name, _pal in (('dark', TC.NIGHT_CARD), ('light', TC.DAY_CARD)):
        for _what, _screen in (('taller', TC.early_look_screen(_pal)),
                               ('stacked', TC.stacked_screen(_pal))):
            _lo = look(_screen, box=LOW)
            eq('a %s %s card whose box read no journey is not rescued (%r)'
               % (_name, _what, _lo['text'][:30]),
               (_lo['parsed']['pay'], _lo['cropFrom']), (None, 'drawn'))

    # A card stacked above a DoorDash-shaped offer, bigger payout, no button of
    # its own, and the box drawn so it holds the deadline and not the distance.
    # The walk up from the red bar runs through both; the read of both took
    # the upper card's $22.75 and the lower card's 7:15 deadline, agreed with
    # the box on the one figure it had, and — before a second figure was
    # refused — was rescued, complete, at this width on the light card (3 of
    # 60 frames over ten mount widths). The lower card's "$9 . 40" read as a
    # bare "$9", no headline, so the parser did not cut the text there.
    _said = []
    _rr = PL.rescue_refused

    def _spy(box, found, text):
        _said.append((found['pay'], found['deliverBy'], _rr(box, found, text)))
        return _said[-1][2]

    PL.rescue_refused = _spy
    try:
        _dd = look(TC.dash_stacked_screen(TC.DASH_DAY), box=TC.BOX_DASH, width=640, seed=1)
    finally:
        PL.rescue_refused = _rr
    eq('a found card holding two payouts is refused, and the card above\'s $22.75 '
       'never reaches the panel with this offer\'s deadline',
       (_dd['parsed']['pay'], _dd['cropFrom'], _dd['rescued']), (None, 'drawn', 0))
    eq('...refused for its second figure, on a found read that agreed with the box '
       'on the one figure the box had',
       _said, [(22.75, 1155, 'it holds a second dollar figure \u2014 more than one card')])
    _boxdd = {'pay': None, 'minutes': None, 'miles': None, 'deliverBy': 1155}
    eq('...and "$9" under a "$22.75" is a second figure, headline or not',
       PL.rescue_refused(_boxdd, {'pay': 22.75, 'minutes': None, 'miles': None,
                                  'deliverBy': 1155},
                         'Order in progress\n$22.75\nGuaranteed (incl. tips)\n3.2 imi\n'
                         'Decline\n$9 . 40\nGuaranteed (incl. tips)\n9.8 mi\n'
                         'Deliver by 7:15 PM'),
       'it holds a second dollar figure \u2014 more than one card')
    eq('...while a cents chip on the one card is not',
       PL.OP.payout_figures('$14.48\n+$0.50 included\nEst. delivery 4:15 PM'), 1)

    # ...nor a tip, promo, boost or surge line the card prints about its own
    # pay (OP.PAY_PART). Counted as a second card, each refused a rescued
    # Early-look card on 8 of 8 frames, dark and light over four mount widths:
    # no payout, as with the finder off. And inside the drawn box, under a
    # headline the box cut off, each was taken AS the payout — "Includes $3.00
    # tip" $3.00, PASS at $5.1/hr; "+$2.00 promo" $2.00 at $3.4/hr — on 8 of
    # 8, with the finder never asked because the read had a payout.
    eq('...nor a tip, promo, boost or surge line on the one card',
       [PL.OP.payout_figures('%s\n$14.48\nIncludes expected tip\nEst. delivery 4:15 PM' % _l)
        for _l in ('Early look • +$2.00 promo', 'Surge $1.50 extra', 'Boost +$3.00',
                   '+$2.00 Peak Pay', 'Includes $3.00 tip')]
       + [PL.OP.payout_figures('$14.48 incl. $3 tip\nEst. delivery 4:15 PM')], [1] * 6)

    def _early(rep, pal=TC.NIGHT_CARD):
        _rows = [(r[0], rep.get(r[1], r[1])) + r[2:] for r in TC.early_rows()]
        _orig = TC.early_rows
        TC.early_rows = lambda *a, **k: _rows
        try:
            return TC.early_look_screen(pal)
        finally:
            TC.early_rows = _orig

    for _what, _rep in (('a promo line in its header',
                         {'Early look • Order in progress': 'Early look • +$2.00 promo'}),
                        ('"Includes $3.00 tip" inside the box',
                         {'Includes expected tip': 'Includes $3.00 tip'}),
                        ('"+$2.00 promo" inside the box',
                         {'Includes expected tip': '+$2.00 promo'})):
        _pl = look(_early(_rep, TC.DAY_CARD))
        eq('a taller card with %s gives its own $14.48, off the card found'
           % _what, (_pl['parsed']['pay'], _pl['cropFrom']), (14.48, 'found'))

    # A payout is kept off a found card only as cards print one: to the cent,
    # or a whole dollar with its label straight after it.
    _whole = look(TC.early_look_screen(pay='$14'))
    eq('a whole-dollar payout with its label after it is taken off a found card',
       (_whole['parsed']['pay'], _whole['cropFrom']), (14.0, 'found'))
    _cut = look(TC.early_look_screen(pay='$14.'))
    eq('...one with the cents missing is refused, not priced as $14.00',
       (_cut['parsed']['pay'], _cut['cropFrom']), (None, 'drawn'))
    _boxd = {'pay': None, 'minutes': None, 'miles': 8.6, 'deliverBy': 975}
    _at = {'pay': 7.0, 'minutes': None, 'miles': 8.6, 'deliverBy': 975}
    eq('"$7 Guaranteed" is a payout as printed',
       PL.rescue_refused(_boxd, _at, '$7 Guaranteed (incl. tip)\nEst. delivery 4:15 PM'), None)
    eq('...and "$14." is not',
       PL.rescue_refused(_boxd, dict(_at, pay=14.0),
                         '$14.\nIncludes expected tip\nEst. delivery 4:15 PM'),
       'its payout is not printed the way a card prints one')
    # "$14. 48" was the other shape this clause was written for. find_pay now
    # joins it (OP.PAY_CENTS_SPLIT), so it reads $14.48 to the cent and the
    # found card's read is the right figure, not one to refuse.
    eq('..."$14. 48" reads as the $14.48 it is, and is rescued',
       (OP2.parse('$14. 48\nIncludes expected tip\nEst. delivery 4:15 PM')['pay'],
        PL.rescue_refused(_boxd, dict(_at, pay=14.48),
                          '$14. 48\nIncludes expected tip\nEst. delivery 4:15 PM')),
       (14.48, None))

    # --- DoorDash's stops card, taller than a box drawn round an Uber card ---
    #
    # The owner's snaps of 31 Oct: a full-width sheet under a map filling the
    # top half, its payout at 0.45 of the screen, and a box drawn round an Uber
    # card cutting it at the payout (BOX_DD_PAY: "$14.10" flush on the crop's
    # top, money_is_clipped, parse('')) or just under it (BOX_DD_BELOW: the
    # journey and no payout). The finder knows the card by its red pill now
    # (cardfind.DD_SHEET) and is asked first — for the clipped read too, held
    # to the journey under the shaved figure (PL.raise_journey) — and the box
    # raised (RAISE_STEPS) is the fallback when it cannot say. Invented stores.
    DD = TC.dd_stores_screen()
    DD_WIDTH = 680
    _ddb = look(DD, box=TC.BOX_DD_PAY, finder=False, width=DD_WIDTH)
    eq('through the drawn box alone, DoorDash\'s payout flush on the box\'s top is not trusted',
       (_ddb['parsed']['pay'], _ddb['clipped'], _ddb['text'].split('\n')[0][:6]),
       (None, True, '$14.10'))
    _ddl = look(DD, box=TC.BOX_DD_BELOW, finder=False, width=DD_WIDTH)
    eq('...and a box just under it reads the journey and no payout',
       (_ddl['parsed']['pay'], _ddl['parsed']['miles'], _ddl['parsed']['minutes']),
       (None, 8.7, 33.0))
    _dd_top, _dd_pill = TC.DD_TOP / float(TC.H), 1965 / float(TC.H)
    for _bn, _bx in (('flush on the box\'s top', TC.BOX_DD_PAY),
                     ('just above the box', TC.BOX_DD_BELOW)):
        _reads = []
        _rb = PL.Scanner._read_box
        PL.Scanner._read_box = lambda self, *a, **k: _reads.append(list(a[1])) or _rb(self, *a, **k)
        try:
            with Asked() as _asked:
                _dr = look(DD, box=_bx, width=DD_WIDTH)
        finally:
            PL.Scanner._read_box = _rb
        eq('a DoorDash stops card whose payout is %s gets its payout, journey and all, off the '
           'sheet the finder found' % _bn,
           (_dr['parsed']['pay'], _dr['parsed']['miles'], _dr['parsed']['minutes'],
            _dr['parsed']['complete'], _dr['cropFrom'], _dr['rescuedBy'], _dr['rescued']),
           (14.1, 8.7, 33.0, True, 'found', 'finder', 1))
        ok_('...the finder asked once, and read twice: the box, then the sheet from its top to '
            'its pill (%r)' % ([[round(v, 3) for v in r] for r in _reads],),
            _asked.calls == 1 and len(_reads) == 2 and _reads[0] == list(_bx)
            and abs(_reads[1][1] - _dd_top) < 0.01
            and abs(_reads[1][1] + _reads[1][3] - _dd_pill) < 0.01)
        eq('...with nothing raised', _dr['ms'].get('raise', 'absent'), None)
    _ddm = look(TC.dd_stores_screen(pay='$21.35', journey='4 stops (15.0 mi) • 53 min',
                                    tail=('Multiple dropoffs (2 stops)', None)),
                box=TC.BOX_DD_BELOW, width=DD_WIDTH)
    eq('...and the card for two customers the same way',
       (_ddm['parsed']['pay'], _ddm['parsed']['miles'], _ddm['parsed']['minutes'],
        _ddm['rescuedBy']), (21.35, 15.0, 53.0, 'finder'))
    _ddd = look(TC.dd_stores_screen(TC.DARK), box=TC.BOX_DD_PAY, width=DD_WIDTH)
    eq('...and in dark mode', (_ddd['parsed']['pay'], _ddd['rescuedBy']), (14.1, 'finder'))
    # The twelve frames the raise alone never rescued: a light sheet in a
    # left-hand shadow whose stops line did not read, so nothing was raised.
    # The finder needs no stops line, and is sure of the sheet — but its crop
    # read no payout either: "$14.10" sits at the left, in the deepest of the
    # shadow, and was refused for no payout on all twelve of the stops sweep's
    # shadow frames. The found crop is read with its light evened out now
    # (PL.even_light), and reads its own payout off the found card, both
    # drawings, both boxes; the drawn box is read as it was.
    for _name, _scr, _pay in (('one customer', DD, 14.1),
                              ('two customers', TC.dd_stores_screen(
                                  pay='$21.35', journey='4 stops (15.0 mi) • 53 min',
                                  tail=('Multiple dropoffs (2 stops)', None)), 21.35)):
        for _bn, _bx in (('pay', TC.BOX_DD_PAY), ('below', TC.BOX_DD_BELOW)):
            _dsh = look(TC.degrade(_scr, 'shadow'), box=_bx, width=DD_WIDTH, seed=2)
            eq('a light DoorDash sheet (%s, box %s) in a left-hand shadow reads its own payout '
               'off the card the finder found, its light evened out (%r)'
               % (_name, _bn, _dsh['finder']),
               (_dsh['parsed']['pay'], _dsh['cropFrom'], _dsh['rescuedBy']),
               (_pay, 'found', 'finder'))
    # ...evened out on the found crop and only there: a card read through its
    # own box, and the box read before the finder is asked, never are.
    _evened = []
    _el = PL.even_light
    PL.even_light = lambda g: _evened.append(g.shape) or _el(g)
    try:
        look(DD, box=TC.BOX_DD_PAY, finder=False, width=DD_WIDTH)
        look(TC.early_look_screen(), box=BOX, finder=False)
        _n_box = len(_evened)
        look(TC.degrade(DD, 'shadow'), box=TC.BOX_DD_BELOW, width=DD_WIDTH, seed=2)
    finally:
        PL.even_light = _el
    eq('...and no drawn box is evened out, read alone or before its rescue (%d, then %d)'
       % (_n_box, len(_evened) - _n_box), (_n_box, len(_evened) - _n_box), (0, 1))
    _ramp = np.tile(np.clip(np.linspace(60, 240, 400), 0, 255).astype(np.uint8), (300, 1))
    _ramp[140:160, 50:350] = (_ramp[140:160, 50:350] * 0.3).astype(np.uint8)
    _flat = PL.even_light(_ramp)
    # Away from the crop's left and right edges by half the span: there the
    # closing's window runs off the picture and the ground it takes is the
    # lightest within reach (222 at the very edge of this ramp).
    _in = slice(PL.EVEN_LIGHT_SPAN // 2, 400 - PL.EVEN_LIGHT_SPAN // 2)
    ok_('even_light turns a ground lit from a quarter to full into one white, and keeps the ink '
        'dark across it (ground %d-%d, ink %d-%d)' % (
            _flat[:100, _in].min(), _flat[:100, _in].max(), _flat[145:155, 60:340].min(),
            _flat[145:155, 60:340].max()),
        _flat[:100, _in].min() >= 250 and _flat[145:155, 60:340].max() <= 90)

    # THE RAISE: the fallback, when the finder cannot say where the sheet
    # starts. Answered unsure here, so each of its rules is still held.
    def _unsure_finder(grey, box):
        return {'sure': False, 'box': None, 'why': 'held unsure by the test'}

    for _bn, _bx in (('flush on the box\'s top', TC.BOX_DD_PAY),
                     ('just above the box', TC.BOX_DD_BELOW)):
        _reads = []
        _rb = PL.Scanner._read_box
        PL.Scanner._read_box = lambda self, *a, **k: _reads.append(list(a[1])) or _rb(self, *a, **k)
        try:
            with Asked(_unsure_finder):
                _dr = look(DD, box=_bx, width=DD_WIDTH)
        finally:
            PL.Scanner._read_box = _rb
        eq('with the finder unsure, a DoorDash stops card whose payout is %s gets its payout off '
           'the box raised' % _bn,
           (_dr['parsed']['pay'], _dr['parsed']['miles'], _dr['parsed']['minutes'],
            _dr['parsed']['complete'], _dr['cropFrom'], _dr['rescuedBy'], _dr['rescued']),
           (14.1, 8.7, 33.0, True, 'found', 'raised', 1))
        eq('...read twice: the box, then the box raised %.2f with its bottom kept'
           % PL.RAISE_STEPS[0],
           [[round(v, 3) for v in r] for r in _reads],
           [[round(v, 3) for v in _bx],
            [_bx[0], round(_bx[1] - PL.RAISE_STEPS[0], 3), _bx[2],
             round(_bx[3] + PL.RAISE_STEPS[0], 3)]])
    with Asked(_unsure_finder):
        _ddr = look(TC.dd_stores_screen(TC.DARK), box=TC.BOX_DD_PAY, width=DD_WIDTH)
    eq('...and in dark mode', (_ddr['parsed']['pay'], _ddr['rescuedBy']), (14.1, 'raised'))
    # ...and what the raise cost, on `ms` as `raise` (scan_pi's health line
    # counts it: the Pi's cost of this was an estimate): the raised reads'
    # time, inside the read's total; None on a read that never raised.
    ok_('a raised read carries its raised reads\' time on `ms` as `raise`, within the total '
        '(%r of %r)' % (_ddr['ms'].get('raise'), _ddr['ms']['total']),
        isinstance(_ddr['ms'].get('raise'), float)
        and 0 < _ddr['ms']['raise'] <= _ddr['ms']['total'])
    # With the finder off, nothing is raised: cardFinder is the one switch for
    # reading outside the drawn box.
    _ddo = look(DD, box=TC.BOX_DD_BELOW, finder=False, width=DD_WIDTH)
    eq('cardFinder off raises nothing, and the payout stays lost',
       (_ddo['parsed']['pay'], _ddo['cropFrom'], _ddo['ms'].get('raise', 'absent')),
       (None, 'drawn', None))
    # A card stacked above it on one sheet, no button of its own and a bigger
    # payout. The finder walks through both to the upper card's top (the
    # sheet's walk sees no hairline), and its read holds both dollar figures
    # and is refused; the raise then reaches DoorDash's own payout first. At
    # every width and both boxes, the card above's never reaches the panel.
    _up = (762, [(782, 'Order in progress', 34, False), (872, '$22.75', 86, True)])
    _stk = TC.dd_stores_screen(upper=_up)
    _stacked = []
    for _w in (600, 680, 760):
        for _bx in (TC.BOX_DD_PAY, TC.BOX_DD_BELOW):
            _dds = look(_stk, box=_bx, width=_w)
            _stacked.append((_dds['parsed']['pay'], _dds['parsed']['miles']))
            if _w == DD_WIDTH and _bx is TC.BOX_DD_PAY:
                eq('a card stacked above the DoorDash card gives the panel the DoorDash card\'s '
                   'payout, never its own, off the box raised after the sheet was refused',
                   (_dds['parsed']['pay'], _dds['parsed']['miles'], _dds['rescuedBy']),
                   (14.1, 8.7, 'raised'))
    ok_('...and never the card above\'s $22.75, at three widths and both boxes (%r)' % (_stacked,),
        all(_p in (None, 14.1) for _p, _m in _stacked)
        and all(_m == 8.7 for _p, _m in _stacked if _p is not None))
    # ...and a found or raised read is refused by every rule a found card is,
    # said as `finder`: two dollar figures (a card above in the crop), a
    # journey moved, and — DoorDash's sheet's read held to the raise's rule —
    # no stops line. Faked from the second read on: with the finder asked as
    # it is, the sheet's read is refused, then the raise is read and refused
    # for the same reason (three reads); with it held unsure, the raise alone
    # (two).
    for _what, _txt, _want, _finder_on in (
            ('a second dollar figure', '$22.75\n3 stops (8.7 mi) - 33 min\n'
             '$14.10 incl. tips\n3 stops (8.7 mi) - 33 min',
             'it holds a second dollar figure', False),
            ('a journey figure moved', '$14.10 incl. tips\n3 stops (9.7 mi) - 33 min',
             'it reads a different miles from the box', False),
            ('a second dollar figure', '$22.75\n3 stops (8.7 mi) - 33 min\n'
             '$14.10 incl. tips\n3 stops (8.7 mi) - 33 min',
             'it holds a second dollar figure', True),
            ('no stops line', '$14.10 incl. tips\n8.7 mi - 33 min\n& Lark Owl Pizza',
             'no stops line in it', True)):
        _rb = PL.Scanner._read_box
        _calls = []

        def _fake(self, screen, box, g, dark=None, _rb=_rb, _txt=_txt, _calls=_calls):
            _calls.append(list(box))
            got = _rb(self, screen, box, g, dark)
            if len(_calls) == 1:
                return got
            return dict(got, text=_txt, parsed=OP2.parse(_txt), clipped=False)

        PL.Scanner._read_box = _fake
        try:
            with Asked(None if _finder_on else _unsure_finder) as _asked:
                _rf = look(DD, box=TC.BOX_DD_BELOW, width=DD_WIDTH)
        finally:
            PL.Scanner._read_box = _rb
        ok_('a %s read with %s is refused, and says so (%r)'
            % ('found and a raised' if _finder_on else 'raised', _what, _rf['finder']),
            _rf['parsed']['pay'] is None and _rf['cropFrom'] == 'drawn'
            and (_rf['finder'] or '').startswith('raised the box 0.09 and refused it: ' + _want)
            and len(_calls) == (3 if _finder_on else 2) and _asked.calls == 1)
        ok_('...and its raised read\'s time is on `ms` all the same, as `raise` (%r): a refused '
            'raise costs what a kept one does' % (_rf['ms'].get('raise'),),
            isinstance(_rf['ms'].get('raise'), float) and _rf['ms']['raise'] > 0)
    # ...a box that read no stops line, or no journey, is never raised: an
    # Uber card (the unsure finder above changed nothing on EARLY), and
    # DoorDash's text with its journey lost.
    eq('only a DoorDash stops card with its journey read is raised',
       # (A clipped read's own reading is parse(''), as _read_box leaves it.)
       [PL.raise_journey({'text': t, 'parsed': OP2.parse('' if c else t), 'clipped': c})
        is not None
        for t, c in (('3 stops (8.7 mi) - 33 min\n& Lark Owl Pizza', False),
                     ('$14.10 incl. tips\n3 stops (8.7 mi) - 33 min', True),
                     ('$14.10 incl. tips\n3 stops (8.7 mi) - 33 min', False),
                     ('Est. delivery 4:15 PM • 8.6 mi\nDave\'s', False),
                     ('3 stops\n& Lark Owl Pizza', False))],
       [True, True, False, False, False])
    # ...and a clipped read that is not DoorDash's stops card asks the finder
    # no more than it did: the clipped Uber card has no journey to hold a
    # found read to, and no stops line.
    # (The box's top at 0.528 shaves "$14.48" on the Early-look card: clipped,
    # parse(''), at 720px.)
    with Asked() as _asked:
        _cl = look(TC.early_look_screen(), box=[BOX[0], 0.528, BOX[2], 1 - 0.528])
    eq('a clipped read of an Uber card is not a reason to ask the finder',
       (_cl['clipped'], _cl['parsed']['pay'], _asked.calls), (True, None, 0))

    # A left-hand shadow on the cards the finder cannot see the edge of ends
    # with no payout; on the one it can, with the card's own. Never another.
    for _name, _pal in (('dark', TC.NIGHT_CARD), ('light', TC.DAY_CARD),
                        ('dark-on-dark', TC.NIGHT_ALL)):
        for _seed in range(2):
            _ls = look(TC.degrade(TC.early_look_screen(_pal), 'shadow', seed=_seed),
                       width=(640, 780)[_seed], seed=_seed + 1)
            _p = _ls['parsed']
            ok_('a %s card in a left-hand shadow ends with no payout or its own, never '
                'another figure (%r)' % (_name, (_p['pay'], _p['miles'], _p['deliverBy'])),
                _p['pay'] is None or (_p['pay'], _p['miles'], _p['deliverBy']) == (14.48, 8.6, 975))

    # --- the crop that rescued this card, read first on its next read ---------
    #
    # The owner's rig, 2 Nov: "2 read the payout off a taller card found above
    # the card box; 2 raised +4559ms median" — every read of a DoorDash stops
    # card through a box drawn round an Uber card paid for the box's failed
    # read and the rescue again, beat after beat. PL.CARD_BOX_FOR: the crop
    # that rescued it is read first while the same card is up, and kept only
    # under the rescue's own rules. Through Scanner.read (look, then settle),
    # as the loop reads: the memory is settle's. A fresh sensor draw per read.
    class Clock(object):
        def __init__(self):
            self.t = 1000.0

        def __call__(self):
            return self.t

    def reader(box=TC.BOX_DD_BELOW, width=DD_WIDTH, finder=True):
        s = PL.Scanner(quad=np.array(TC.screen_corners(width), np.float32), roi=list(box),
                       card_share=box[3], card_finder=finder)
        s.clock = Clock()
        return s

    def read_counted(s, screen, width=DD_WIDTH, seed=2, whole=False):
        """One read through s, with every crop read and every finder ask counted."""
        _crops = []
        _rb = PL.Scanner._read_box
        PL.Scanner._read_box = lambda self, *a, **k: _crops.append(list(a[1])) or _rb(self, *a, **k)
        try:
            with Asked() as _a:
                if whole:
                    g = s.geometry(whole=True)
                    o = s.settle([s._look(TC.mount(screen, width, seed=seed), None, g)], g)[0]
                else:
                    o = s.read(TC.mount(screen, width, seed=seed))
        finally:
            PL.Scanner._read_box = _rb
        return o, _crops, _a.calls

    _sk = reader()
    _o1, _c1, _f1 = read_counted(_sk, DD, seed=2)
    eq('the first read of a DoorDash stops card is rescued off the sheet as before, and the '
       'sheet\'s crop is remembered with its journey and its stops line',
       (_o1['parsed']['pay'], _o1['rescuedBy'], _o1['cardBox'], _o1['ms']['cardBox'],
        _sk.card_box is not None and _sk.card_box['box'] == _o1['crop'],
        _sk.card_box and (_sk.card_box['journey'], _sk.card_box['stops'], _sk.card_box['by'])),
       (14.1, 'finder', None, None, True,
        ({'minutes': 33.0, 'miles': 8.7, 'deliverBy': None}, True, 'finder')))
    _sk.clock.t += 5.0
    _o2, _c2, _f2 = read_counted(_sk, DD, seed=3)
    eq('...the next read of it is ONE read, through that crop, its own payout off it: the box '
       'unread, the finder unasked, nothing raised',
       (_o2['parsed']['pay'], _o2['parsed']['miles'], _o2['parsed']['minutes'],
        _o2['parsed']['complete'], _o2['cropFrom'], _o2['rescuedBy'], _o2['cardBox'],
        _c2 == [_o1['crop']], _f2, _o2['ms']['raise'], _o2['finder']),
       (14.1, 8.7, 33.0, True, 'found', 'finder', 'kept', True, 0, None, None))
    ok_('...its read of the crop timed on `ms` as `cardBox`, within the total (%r of %r)'
        % (_o2['ms']['cardBox'], _o2['ms']['total']),
        0 < _o2['ms']['cardBox'] <= _o2['ms']['total'])
    eq('...and the memory\'s clock renewed by the read that kept it', _sk.card_box['at'],
       _sk.clock.t)

    # The card changes between reads. Another DoorDash card on the same
    # journey with a different payout: read through the remembered crop, it
    # reads ITS payout, not the last card's — nothing of a payout is carried.
    _o3, _c3, _ = read_counted(_sk, TC.dd_stores_screen(pay='$16.40'), seed=4)
    eq('a different card on the same journey read through the remembered crop gives its own '
       '$16.40, never the last card\'s $14.10',
       (_o3['parsed']['pay'], _o3['cardBox'], len(_c3)), (16.4, 'kept', 1))
    # ...and one on another journey refuses the crop for it, and is read by the
    # box and the chain exactly as a first read is, then remembered in its turn.
    _many = TC.dd_stores_screen(pay='$21.35', journey='4 stops (15.0 mi) • 53 min',
                                tail=('Multiple dropoffs (2 stops)', None))
    _o4, _c4, _f4 = read_counted(_sk, _many, seed=5)
    eq('a card on another journey refuses the remembered crop and is read as a first read is, '
       'its own $21.35 off the sheet the finder found',
       (_o4['parsed']['pay'], _o4['parsed']['miles'], _o4['cardBox'], _o4['rescuedBy'],
        _c4[1] == list(TC.BOX_DD_BELOW), _f4),
       (21.35, 15.0, None, 'finder', True, 1))
    ok_('...said why (%r), and its own crop and journey remembered in place of the last'
        % (_o4['cardBoxSaid'],),
        (_o4['cardBoxSaid'] or '').startswith('it reads a different')
        and _sk.card_box['journey']['miles'] == 15.0 and _sk.card_box['box'] == _o4['crop'])

    # A card stacked above, arriving on the same journey after the crop was
    # learned: never the card above's $22.75, at three widths and both boxes.
    _up = (762, [(782, 'Order in progress', 34, False), (872, '$22.75', 86, True)])
    _stk = TC.dd_stores_screen(upper=_up)
    _after = []
    for _w in (600, 680, 760):
        for _bx in (TC.BOX_DD_PAY, TC.BOX_DD_BELOW):
            _s = reader(box=_bx, width=_w)
            read_counted(_s, DD, width=_w, seed=2)
            _learned = _s.card_box is not None
            _s.clock.t += 3.0
            _os, _, _ = read_counted(_s, _stk, width=_w, seed=3)
            # ...and learned ON the stacked screen, then read again.
            _s2 = reader(box=_bx, width=_w)
            _ot, _, _ = read_counted(_s2, _stk, width=_w, seed=2)
            _s2.clock.t += 3.0
            _ou, _, _ = read_counted(_s2, _stk, width=_w, seed=3)
            _after.append((_learned, _os['parsed']['pay'], _os['parsed']['miles'],
                           _ou['parsed']['pay'], _ou['parsed']['miles'], _ou['cardBox']))
    ok_('a card stacked above, after the DoorDash card\'s crop was learned or learned on it: '
        'the DoorDash card\'s $14.10 or nothing, never the card above\'s $22.75 (%r)' % (_after,),
        all(_p in (None, 14.1) and _q in (None, 14.1) for _l, _p, _m, _q, _n, _k in _after)
        and all(_m == 8.7 for _l, _p, _m, _q, _n, _k in _after if _p is not None)
        and all(_n == 8.7 for _l, _p, _m, _q, _n, _k in _after if _q is not None))
    ok_('...and the crop learned on the stacked screen is kept on its next read somewhere (%r)'
        % ([_k for _l, _p, _m, _q, _n, _k in _after],),
        any(_k == 'kept' for _l, _p, _m, _q, _n, _k in _after))

    # What forgets it.
    _sf = reader()
    read_counted(_sf, DD, seed=2)
    _remembered = _sf.card_box is not None
    _sf.clock.t += PL.CARD_BOX_FOR + 0.1
    eq('the crop is not offered once it is CARD_BOX_FOR old',
       (_remembered, _sf.geometry().card_box), (True, None))
    _sf.clock.t -= 0.2
    _offered = _sf.geometry().card_box is not None
    _sf.roi = [0.0, 0.40, 1.0, 0.58]
    eq('...nor under a box drawn since it was learned (offered before: %r)' % _offered,
       (_offered, _sf.geometry().card_box), (True, None))
    _sf.roi = list(TC.BOX_DD_BELOW)
    _sf.card_finder = False
    eq('...nor with the card finder off', _sf.geometry().card_box, None)
    _sf.card_finder = True
    eq('...nor on a whole-screen read', _sf.geometry(whole=True).card_box, None)
    _sf.forget_card_box('the box was drawn again')
    eq('...and forget_card_box drops it, saying why',
       (_sf.card_box, _sf.card_box_forgot), (None, 'the box was drawn again'))
    _sw = reader()
    read_counted(_sw, DD, seed=2)
    _ow, _cw, _ = read_counted(_sw, DD, seed=3, whole=True)
    eq('a whole-screen read neither tries the crop nor keeps it',
       (_ow['cardBox'], _cw, _sw.card_box, _sw.card_box_forgot),
       (None, [list(PL.WHOLE_SCREEN)], None, 'a whole-screen read'))
    _sb = reader()
    read_counted(_sb, DD, seed=2)
    _blank = np.full_like(DD, 30)
    _ob, _cb, _ = read_counted(_sb, _blank, seed=3)
    eq('a read with no card in the crop tries it, falls back to the box, and forgets it',
       (_ob['parsed']['pay'], _ob['cardBox'], len(_cb) >= 2, _cb[1] == list(TC.BOX_DD_BELOW),
        _sb.card_box), (None, None, True, True, None))
    _sd = reader()
    read_counted(_sd, DD, seed=2)
    _od, _cd, _ = read_counted(_sd, TC.early_look_screen(), seed=3)
    eq('an Uber card on the next read refuses the crop (no stops line or another journey) and '
       'is never priced off it', (_od['cardBox'], _od['parsed']['pay'] in (None, 14.48)),
       (None, True))

    # A stops line the reader spaced with U+FEFF or U+00A0 is a stops line to
    # the pipeline as it is to find_stores (OP.stops_line): STORES_LINE's \s is
    # ASCII, and asked of the raw text it refused the remembered crop's read
    # for "no stops line in it" and never raised the box over the card whose
    # stores the parser had just read off that line.
    _sp_memo = {'journey': {'minutes': 33.0, 'miles': 8.7, 'deliverBy': None}, 'stops': True}
    eq('a stops line spaced with U+FEFF or U+00A0 is one to the remembered crop and the raise',
       [PL.card_box_refused(_sp_memo, {'parsed': OP2.parse(_t), 'text': _t, 'clipped': False})
        for _t in ('$14.10 incl. tips\n3 stops (8.7﻿mi) - 33 min\nCustomer dropoff',
                   '$14.10 incl. tips\n3 stops (8.7 mi) - 33 min')]
       + [PL.raise_journey({'text': '3 stops (8.7﻿mi) - 33 min\n& Lark Owl Pizza',
                            'parsed': OP2.parse('3 stops (8.7﻿mi) - 33 min\n& Lark Owl Pizza'),
                            'clipped': False}) is not None],
       [None, None, True])

    # card_box_refused holds each of the rescue's rules, and one stricter.
    _memo = {'journey': {'minutes': 33.0, 'miles': 8.7, 'deliverBy': None}, 'stops': True}

    def _cbr(txt, clipped=False):
        return PL.card_box_refused(_memo, {'parsed': OP2.parse('' if clipped else txt),
                                           'text': txt, 'clipped': clipped})

    eq('the remembered crop\'s read stands only as the rescue\'s would',
       [_cbr('$14.10 incl. tips\n3 stops (8.7 mi) - 33 min\nCustomer dropoff'),
        _cbr('$14.10 incl. tips\n3 stops (8.7 mi) - 33 min', clipped=True),
        _cbr('$14.10 incl. tips\n3 stops (9.7 mi) - 33 min'),
        _cbr('$14.10 incl. tips\n3 stops (8.7 mi)'),
        _cbr('$22.75\n3 stops (8.7 mi) - 33 min\n$14.10 incl. tips\n3 stops (8.7 mi) - 33 min'),
        _cbr('$14 x\n3 stops (8.7 mi) - 33 min'),
        _cbr('$14.\n3 stops (8.7 mi) - 33 min'),
        _cbr('$14.10 incl. tips\n8.7 mi - 33 min')],
       [None, 'no payout (clipped)',
        'it reads a different miles from the card it was learned on',
        'it reads a different minutes from the card it was learned on',
        'it holds a second dollar figure — more than one card',
        'its payout is not printed the way a card prints one',
        # "$14." is cents the reader lost, no payout at all (OP.CENTS_LOST).
        'no payout',
        'no stops line in it'])

# --- the rescue's next read, started ahead on a spare core -----------------
#
# PL._SPARE_WORKERS: the finder and its read of the card it found start beside
# the box's read, and the box raised 0.18 beside the read raised 0.09. Held:
# every answer is the one the chain gives reading each link in place —
# figures, crop, text, which rescue, and why not — over the screens the
# block above reads, both themes, both DoorDash boxes, the stacked cards and
# the raise.
if TC.available():
    def _both(screen, box, width, seed=1, finder=None):
        got = []
        for on in (False, True):
            PL.spare_cores(on)
            if finder is None:
                o = look(screen, box=box, width=width, seed=seed)
            else:
                with Asked(finder):
                    o = look(screen, box=box, width=width, seed=seed)
            got.append((o['parsed']['pay'], o['parsed']['miles'], o['parsed']['minutes'],
                        o['parsed']['deliverBy'], o['crop'], o['cropFrom'], o['rescuedBy'],
                        o['finder'], o['text'], o['clipped']))
        return got

    _same = []
    for _scr, _bx, _w in ((TC.early_look_screen(), BOX, 720),
                          (TC.early_look_screen(TC.DAY_CARD), BOX, 600),
                          (TC.two_order_screen(), BOX, 760),
                          (TC.stacked_screen(), BOX, 720),
                          (TC.exclusive_screen(), BOX, 720),
                          (TC.dash_stacked_screen(), TC.BOX_DASH, 680),
                          (DD, TC.BOX_DD_PAY, 600), (DD, TC.BOX_DD_BELOW, 760),
                          (TC.dd_stores_screen(TC.DARK), TC.BOX_DD_BELOW, 680),
                          (TC.degrade(DD, 'shadow', seed=0), TC.BOX_DD_PAY, 680),
                          (_stk, TC.BOX_DD_PAY, 680)):
        _b = _both(_scr, _bx, _w, seed=2)
        _same.append(_b[0] == _b[1])
        if _b[0] != _b[1]:
            print('  spare cores changed %r into %r' % (_b[0][:8], _b[1][:8]))
    eq('with the rescue\'s next read started ahead on a spare core, every read gives what the '
       'chain gives reading each link in place: figures, crop, text and rescue',
       _same, [True] * len(_same))
    # The raise, both steps: the finder held unsure, the 0.18 read started
    # beside the 0.09 one — taken where 0.09 found no payout, dropped where
    # it found one.
    _rs = [_both(DD, _bx, DD_WIDTH, seed=2, finder=_unsure_finder)
           for _bx in (TC.BOX_DD_PAY, TC.BOX_DD_BELOW)]
    eq('...and so does the raise, the next step started beside it',
       [_r[0] == _r[1] for _r in _rs], [True, True])
    eq('...the stops card still off the box raised', [_r[1][6] for _r in _rs],
       ['raised', 'raised'])

    # Started ahead only where the chain could ask: none on a read with no
    # drawn box above it to look in, nor with the spare cores switched off
    # (scan_pi's heat guard, --no-parallel).
    _offered = []
    _real_ahead = PL._ahead
    PL._ahead = lambda fn: _offered.append(1) or _real_ahead(fn)
    try:
        PL.spare_cores(True)
        _s = PL.Scanner(quad=np.array(TC.screen_corners(WIDTH), np.float32))
        _s._look(TC.mount(TC.uberx_screen(), WIDTH), None, _s.geometry())
        _n_centred = len(_offered)
        look(EARLY)
        _n_drawn = len(_offered) - _n_centred
        PL.spare_cores(False)
        _before = PL._spare_pool() and PL._ahead(lambda: 1)
    finally:
        PL._ahead = _real_ahead
    eq('nothing is started ahead on a read through the centred crop, and the finder\'s answer '
       'is on a read through a drawn box', (_n_centred, _n_drawn >= 1), (0, True))
    eq('...and with the spare cores switched off, nothing is offered one', _before, None)
    eq('switching them returns whether it changed',
       (PL.spare_cores(False), PL.spare_cores(True), PL.spare_cores(True)), (False, True, False))

# --- the polarity's figures, off one histogram ----------------------------
#
# The three figures is_dark_mode decides on (PL._order_levels) are numpy's
# own: np.percentile(5, 95) and np.median to the bit, odd and even
# sizes, one pixel, flat, two-level and noise.
_rng = np.random.RandomState(7)
_pics = [np.array([[200]], np.uint8), np.full((3, 4), 17, np.uint8),
         np.array([[0, 255]], np.uint8)]
_pics += [_rng.randint(0, 256, (_rng.randint(1, 90), _rng.randint(1, 90))).astype(np.uint8)
          for _ in range(60)]
_pics += [np.where(_rng.rand(41, 37) < 0.3, 30, 220).astype(np.uint8) for _ in range(10)]
eq('the polarity\'s figures off a histogram are np.percentile\'s and np.median\'s, to the bit',
   [PL._order_levels(_p) == (float(np.percentile(_p, 5)), float(np.percentile(_p, 95)),
                             float(np.median(_p))) for _p in _pics], [True] * len(_pics))


# --- a read that hangs does not hold the process open ----------------------------
# The read pool's threads were a ThreadPoolExecutor's, which the interpreter
# joins on the way out: a read stuck inside the engine kept the scanner alive
# after it had stopped, for as long as the read lasted (30.4 s for a read held
# 30 s, measured through scan_pi.Reader) — for ever for one that never returns.
# A real paired read, in its own interpreter, with the read held 60 s; the
# process must be gone well before that.
import subprocess                                              # noqa: E402
import time as _time                                           # noqa: E402

_HUNG = '''
import sys, threading, time
sys.path.insert(0, %r)
import numpy as np
import pipeline as PL
PL.Scanner._look = lambda self, frame, now=None, geom=None: time.sleep(60)
sc = PL.Scanner(quad=np.array([[0, 0], [99, 0], [99, 199], [0, 199]], np.float32))
frame = np.zeros((200, 100, 3), np.uint8)
threading.Thread(target=sc.look_many, args=([frame, frame],), daemon=True).start()
time.sleep(0.5)
''' % os.path.dirname(os.path.abspath(__file__))
_t0 = _time.monotonic()
try:
    _left = subprocess.run([sys.executable, '-c', _HUNG], capture_output=True, timeout=90,
                           env=dict(os.environ, OMP_THREAD_LIMIT='1')).returncode
except subprocess.TimeoutExpired:
    _left = 'still running at 90 s'
_took = _time.monotonic() - _t0
ok_('a hung paired read does not delay exit past ~4 s (exited %r after %.1f s)'
    % (_left, _took), _left == 0 and _took < 4.0)

# ...and the engine a hung read is still inside is not ended under it at exit.
class _Engine(object):
    def __init__(self, reading):
        self.reading, self.closed = reading, False

    def close(self):
        self.closed = True


_held = PL._TESS_OPEN[:]
_busy, _idle = _Engine(True), _Engine(False)
PL._TESS_OPEN[:] = [_busy, _idle]
try:
    PL._close_engines()
finally:
    PL._TESS_OPEN[:] = _held
eq('at exit an engine a read is still inside is left alone, and an idle one is closed',
   (_busy.closed, _idle.closed), (False, True))

# --- every box clamped to the image before it is read (the 7 Nov 2026 log) ----
#
# The rig's log that night had leptonica's "Error in boxClipToRectangle: box
# outside rectangle" / "Error in pixScanForForeground: invalid box" again and
# again. A box past the image is what those words suggest, so every crop the
# reader is handed passes PL.clamp_box (in crop(), and where the raised and
# remembered boxes are made): a box past each edge reads the very pixels and
# the very text of the box clamped by hand, and leptonica says nothing about
# it on stderr — the process's own fd 2, where the engine in this process
# writes, captured around the read.
import tempfile                                               # noqa: E402
import testcards as TC                                        # noqa: E402


def _stderr_of(fn):
    """(fn's answer, what was written to fd 2 while it ran)."""
    keep = os.dup(2)
    with tempfile.TemporaryFile() as tmp:
        os.dup2(tmp.fileno(), 2)
        try:
            got = fn()
        finally:
            os.dup2(keep, 2)
            os.close(keep)
        tmp.seek(0)
        return got, tmp.read().decode('utf-8', 'replace')


eq('clamp_box: a box inside the image is the same floats',
   PL.clamp_box([0.1, 0.25, 0.7, 0.5]), [0.1, 0.25, 0.7, 0.5])
_r9 = lambda b: [round(v, 9) for v in b]                      # noqa: E731
eq('...past each edge, the edge moved to the image\'s, the other axis as it was',
   [_r9(PL.clamp_box(b)) for b in ([-0.2, 0.3, 0.8, 0.4], [0.3, -0.1, 0.4, 0.5],
                                   [0.5, 0.3, 0.7, 0.4], [0.2, 0.7, 0.6, 0.5])],
   [[0.0, 0.3, 0.6, 0.4], [0.3, 0.0, 0.4, 0.4], [0.5, 0.3, 0.5, 0.4], [0.2, 0.7, 0.6, 0.3]])
eq('...an edge that is not a number is the image\'s own, and a box wholly outside has no '
   'width at that edge',
   (_r9(PL.clamp_box([float('nan'), 0.2, 0.5, 0.5])), _r9(PL.clamp_box([1.4, 0.2, 0.3, 0.5])),
    PL.clamp_box(None)),
   ([0.0, 0.2, 1.0, 0.5], [1.0, 0.2, 0.0, 0.5], [0.0, 0.0, 1.0, 1.0]))
_cb_screen = TC.uberx_screen() if TC.available() else None
if _cb_screen is not None:
    _cb_scanner = PL.Scanner(quad=None, roi=None)
    _cb_g = _cb_scanner.geometry()
    _cb_card = [0.0, 0.42, 1.0, 0.5]
    _cb_edges = {'left': ([-0.25, 0.42, 1.25, 0.5], _cb_card),
                 'top': ([0.0, -0.3, 1.0, 1.22], [0.0, 0.0, 1.0, 0.92]),
                 'right': ([0.0, 0.42, 1.4, 0.5], _cb_card),
                 'bottom': ([0.0, 0.42, 1.0, 0.9], [0.0, 0.42, 1.0, 0.58])}
    _cb_got = {}
    for _edge, (_past, _inside) in _cb_edges.items():
        _same_px = np.array_equal(PL.crop(_cb_screen, _past), PL.crop(_cb_screen, _inside))
        (_a, _b), _err = _stderr_of(lambda: (_cb_scanner._read_box(_cb_screen, _past, _cb_g),
                                             _cb_scanner._read_box(_cb_screen, _inside, _cb_g)))
        _cb_got[_edge] = (_same_px, _a['text'] == _b['text'] and bool(_a['text'].strip()),
                          'box outside rectangle' in _err or 'invalid box' in _err,
                          _a['parsed']['pay'])
    eq('a read box past each edge of the screen reads the pixels and the text of the box '
       'clamped by hand, with nothing from leptonica on stderr (%r)' % (_cb_got,),
       {k: v[:3] for k, v in _cb_got.items()},
       {k: (True, True, False) for k in _cb_edges})
    eq('...and the card\'s payout off every one of them', sorted({v[3] for v in _cb_got.values()}),
       [16.05])
    # The remembered rescue crop and a raised box are kept clamped, so what
    # reader.json says was read is the box that was.
    _cb_s2 = PL.Scanner(quad=None, roi=[0.0, 0.4, 1.0, 0.7])
    _cb_s2.card_box = None
    _cb_s2._remember_card_box({'cardBox': None, 'cropFrom': 'found', 'crop': [-0.1, 0.3, 1.3, 0.8],
                               'parsed': {'pay': 9.0, 'minutes': 20, 'miles': 4.0,
                                          'deliverBy': None}, 'text': ''},
                              _cb_s2.geometry())
    eq('...the remembered rescue crop is stored clamped',
       (_cb_s2.card_box or {}).get('box'), [0.0, 0.3, 1.0, 0.7])
    # The map label's band and its pill boxes: a box past the band's edges is
    # cut as the box clamped to it.
    import scan_pi as SP                                      # noqa: E402
    _cb_band = cv2.cvtColor(_cb_screen[:300], cv2.COLOR_GRAY2BGR) if _cb_screen.ndim == 2 \
        else _cb_screen[:300].copy()
    cv2.rectangle(_cb_band, (40, 100), (520, 150), (30, 30, 30), -1)
    cv2.putText(_cb_band, '4821 Kestrel Dr', (70, 138), cv2.FONT_HERSHEY_SIMPLEX, 1.2,
                (255, 255, 255), 2)
    _cb_bw = _cb_band.shape[1]
    _cb_lab = {}
    for _edge, _box in (('left', (-60, 100, 580, 50)), ('top', (40, -20, 480, 170)),
                        ('right', (40, 100, _cb_bw + 200, 50)), ('bottom', (40, 100, 480, 900))):
        _x0, _y0 = max(0, _box[0]), max(0, _box[1])
        _x1 = min(_cb_bw, _box[0] + _box[2])
        _y1 = min(_cb_band.shape[0], _box[1] + _box[3])
        _a = SP.map_label_image(_cb_band, _box)
        _b = SP.map_label_image(_cb_band, (_x0, _y0, _x1 - _x0, _y1 - _y0))
        _cb_lab[_edge] = (_a is None and _b is None) or (
            _a is not None and _b is not None and np.array_equal(_a, _b))
    eq('...and a map label box past each edge of the band is cut as the box clamped to it',
       _cb_lab, {k: True for k in ('left', 'top', 'right', 'bottom')})

# --- one gate for every engine (PL.OCR_SLOTS) ----------------------------------
#
# At most OCR_SLOTS tesseracts at once, a card read first, then the rescue's
# links on the spare threads, then the map label; a link the chain let go of
# is stopped at its slot. Held with stand-in engine calls on real threads
# (the order slots are handed out in), then with real reads (the answers).
import threading                                               # noqa: E402


def _hold(gate, role, began, release, order, job=None):
    """A thread that takes a slot as `role`, says so, and holds it until
    `release` is set. `job` is the spare link's Future, for a dropped one."""
    def run():
        PL._SLOT_LOCAL.role = role
        PL._SLOT_LOCAL.job = job
        try:
            gate.take(role)
        except PL._Dropped:
            order.append(role + ' stopped')
            began.set()
            return
        order.append(role)
        began.set()
        release.wait(5)
        gate.give()
    t = threading.Thread(target=run, daemon=True)
    t.start()
    return t


def _settle():
    _time.sleep(0.15)


_gate = PL._OcrSlots(2)
_order, _go = [], [threading.Event() for _ in range(5)]
_up = [threading.Event() for _ in range(5)]
_a = _hold(_gate, 'card', _up[0], _go[0], _order)
_b = _hold(_gate, 'card', _up[1], _go[1], _order)
_up[0].wait(2), _up[1].wait(2)
_c = _hold(_gate, 'label', _up[2], _go[2], _order)
_settle()
_d = _hold(_gate, 'spare', _up[3], _go[3], _order)
_settle()
_e = _hold(_gate, 'card', _up[4], _go[4], _order)
_settle()
eq('[slots] two engines read at once; a third waits, whatever asked', _order, ['card', 'card'])
_go[0].set()
_up[4].wait(2)
_settle()
eq('[slots] a slot given back goes to the card read that asked last, ahead of the label and '
   'the spare link that asked before it', _order, ['card', 'card', 'card'])
_go[1].set()
_up[3].wait(2)
_settle()
eq('[slots] ...and the next to the spare link, ahead of the label', _order[3:], ['spare'])
_go[4].set()
_up[2].wait(2)
_settle()
eq('[slots] ...and the label last', _order[4:], ['label'])
for _ev in _go:
    _ev.set()
for _t in (_a, _b, _c, _d, _e):
    _t.join(2)
_w = _gate.taken()
eq('[slots] what waited is counted by role: the card read, the spare link and the label once '
   'each, of three, one and one asks',
   ({r: len(_w[r]['waited']) for r in PL.SLOT_ROLES}, {r: _w[r]['asks'] for r in PL.SLOT_ROLES}),
   ({'card': 1, 'spare': 1, 'label': 1}, {'card': 3, 'spare': 1, 'label': 1}))
eq('[slots] ...and never more than two engines read at once', (_gate.most, max(_w['spent'])), (2, 2))
eq('[slots] ...and taking the figures starts them again',
   {r: _gate.taken()[r]['asks'] for r in PL.SLOT_ROLES}, {'card': 0, 'spare': 0, 'label': 0})

# A spare link the chain let go of while it waited for its slot is stopped
# there — its answer was thrown away — and counted; one still wanted reads.
_gate = PL._OcrSlots(1)
_order, _go1, _up1 = [], threading.Event(), threading.Event()
_holder = _hold(_gate, 'card', _up1, _go1, _order)
_up1.wait(2)
from concurrent import futures as _futures                     # noqa: E402
_let_go, _wanted = _futures.Future(), _futures.Future()
_upx, _upy, _goy = threading.Event(), threading.Event(), threading.Event()
_x = _hold(_gate, 'spare', _upx, threading.Event(), _order, job=_let_go)
_y = _hold(_gate, 'spare', _upy, _goy, _order, job=_wanted)
_settle()
_let_go.dropped = True
_gate.poke()
_upx.wait(2)
_go1.set()
_upy.wait(2)
eq('[slots] a dropped link waiting for its slot is stopped there; the link still wanted reads',
   sorted(_order), sorted(['card', 'spare stopped', 'spare']))
eq('[slots] ...and the stopped one is counted', _gate.taken()['stopped'], 1)
_goy.set()
_y.join(2)

# No limit (0, UBERSCAN_OCR_SLOTS=0): every engine reads when its thread asks.
_gate = PL._OcrSlots(0)
_order, _gos, _ups = [], [threading.Event() for _ in range(4)], [threading.Event() for _ in range(4)]
_ts = [_hold(_gate, r, _ups[i], _gos[i], _order)
       for i, r in enumerate(('card', 'card', 'spare', 'label'))]
for _ev in _ups:
    _ev.wait(2)
eq('[slots] with no limit, four engines read at once and none waited',
   (sorted(_order), sum(len(v['waited']) for k, v in _gate.taken().items()
                        if k in PL.SLOT_ROLES)),
   (sorted(['card', 'card', 'spare', 'label']), 0))
for _ev in _gos:
    _ev.set()
eq('[slots] UBERSCAN_OCR_SLOTS: a whole number at or above 0 is the slots, anything else the '
   'default',
   [PL._slots_from_env(2, {'UBERSCAN_OCR_SLOTS': v}) for v in ('0', '3', ' 1 ', '-1', 'two', '')],
   [0, 3, 1, 2, 2, 2])
# OpenCV's own pool, held at import (PL.CV_THREADS): left alone it is every
# core, and each warp on the loop split four ways across cores the tesseracts
# hold. Asked of a fresh interpreter, since this one's count is whatever the
# import set, and the override has to be read at that import too.
eq('[cv threads] UBERSCAN_CV_THREADS: a whole number at or above 0 is the count, anything else '
   'the default',
   [PL._cv_threads_from_env(2, {'UBERSCAN_CV_THREADS': v}) for v in ('0', '3', ' 1 ', '-1', 'x', '')],
   [0, 3, 1, 2, 2, 2])
_cvprobe = ('import sys; sys.path.insert(0, %r); import pipeline, cv2; print(cv2.getNumThreads())'
            % os.path.dirname(os.path.abspath(__file__)))
import subprocess as _sp  # noqa: E402
_cvenv = dict(os.environ)
_cvenv.pop('UBERSCAN_CV_THREADS', None)
eq('[cv threads] importing the pipeline holds OpenCV to two threads, not every core, and the '
   'environment can say otherwise',
   [_sp.run([sys.executable, '-c', _cvprobe], capture_output=True, text=True,
            env=dict(_cvenv, **extra)).stdout.strip() for extra in ({}, {'UBERSCAN_CV_THREADS': '3'})],
   ['2', '3'])
eq('[slots] four by default, one engine per core: at two the rescue\'s links waited for the box\'s '
   'reads and the rescue took 50% longer (rpi/README.md); the label below the paired read\'s two',
   (PL.OCR_SLOTS, PL.LABEL_BELOW, PL._SLOTS.label_below), (4, 2, 2))

# ...and with slots to spare, the label still waits while the paired read has
# both its frames in the engines, where a spare link does not.
_gate = PL._OcrSlots(4)
_order, _gl = [], [threading.Event() for _ in range(4)]
_ul = [threading.Event() for _ in range(4)]
_p1 = _hold(_gate, 'card', _ul[0], _gl[0], _order)
_p2 = _hold(_gate, 'card', _ul[1], _gl[1], _order)
_ul[0].wait(2), _ul[1].wait(2)
_lb = _hold(_gate, 'label', _ul[2], _gl[2], _order)
_settle()
_sp = _hold(_gate, 'spare', _ul[3], _gl[3], _order)
_ul[3].wait(2)
_settle()
eq('[slots] beside a paired read in full flow the label waits, and a spare link reads',
   _order, ['card', 'card', 'spare'])
_gl[0].set()
_gl[3].set()
_ul[2].wait(2)
eq('[slots] ...and the label reads once fewer than two engines are', _order[3:], ['label'])
for _ev in _gl:
    _ev.set()
for _t in (_p1, _p2, _lb, _sp):
    _t.join(2)
eq('[slots] ocr_slots sets them and says what they were', (PL.ocr_slots(3), PL.ocr_slots(2)),
   (PL.OCR_SLOTS, 3))
try:
    PL.ocr_role('planner')
    _bad_role = False
except ValueError:
    _bad_role = True
ok_('[slots] a role the gate does not rank is refused, not ranked as a card', _bad_role)

# Real reads: the same answers through one slot, two and none — figures, crop,
# text and rescue — over the rescue chain's screens, paired, with a map
# label's engine calls asked between them on a thread of their own. One slot
# is the gate at its tightest: every spare link and every label waits behind
# a card read, and links the chain let go of are stopped.
if TC.available():
    _label_stop = threading.Event()

    def _labels():
        with PL.ocr_role('label'):
            _img = np.full((70, 400), 255, np.uint8)
            cv2.putText(_img, '1256 Maple Run Ln', (8, 50), cv2.FONT_HERSHEY_SIMPLEX, 1.2, 0, 2)
            while not _label_stop.is_set():
                PL.ocr(_img, '--oem 1 --psm 7 -c tessedit_do_invert=0')

    def _paired(screen, box, width, slots):
        PL.ocr_slots(slots)
        q = np.array(TC.screen_corners(width), np.float32)
        s = PL.Scanner(quad=q, roi=list(box), card_share=box[3])
        g = s.geometry()
        frames = [TC.mount(screen, width, seed=2), TC.mount(screen, width, seed=3)]
        outs = s.settle(s.look_many(frames, None, g), g)
        return [(o['parsed']['pay'], o['parsed']['miles'], o['parsed']['minutes'],
                 o['parsed']['deliverBy'], o['crop'], o['cropFrom'], o['rescuedBy'],
                 o['finder'], o['text'], o['clipped']) for o in outs], \
            [o['ms']['slot'] for o in outs]

    PL.spare_cores(True)
    _lt = threading.Thread(target=_labels, daemon=True)
    _lt.start()
    _gsame, _slot_ms = [], []
    PL.ocr_slot_waits(reset=True)
    try:
        for _scr, _bx, _w in ((TC.early_look_screen(), BOX, 720),
                              (DD, TC.BOX_DD_PAY, 600), (DD, TC.BOX_DD_BELOW, 760),
                              (TC.degrade(DD, 'shadow', seed=0), TC.BOX_DD_PAY, 680),
                              (_stk, TC.BOX_DD_PAY, 680), (TC.uberx_screen(), BOX, 680)):
            _got = {}
            for _n in (0, 1, 2):
                _got[_n], _ms_n = _paired(_scr, _bx, _w, _n)
                _slot_ms += _ms_n
            _gsame.append(_got[0] == _got[1] == _got[2])
            if not _gsame[-1]:
                print('  the gate changed %r into %r / %r' % (_got[0][0][:8], _got[1][0][:8],
                                                             _got[2][0][:8]))
    finally:
        _label_stop.set()
        _lt.join(10)
        PL.ocr_slots(PL.OCR_SLOTS)
    _seen = PL.ocr_slot_waits(reset=True)
    eq('[slots] a paired read gives the same figures, crop, text and rescue through one slot, '
       'two, and none, a label read asking beside it', _gsame, [True] * len(_gsame))
    ok_('[slots] ...each read says what its engine calls waited for a slot, in ms (%r)'
        % _slot_ms[:4], all(isinstance(v, float) and v >= 0 for v in _slot_ms))
    ok_('[slots] ...and the label\'s engine calls waited for the card reads\' (%d of %d)'
        % (len(_seen['label']['waited']), _seen['label']['asks']),
        _seen['label']['waited'])

# --- lite's read crop: a window of the sensor, read the same ------------------
#
# Under lite a read copies only the phone's part of the sensor frame
# (PL.read_window, cut in scan_pi), and the read is told where that window sat
# (Geometry.origin) and how big the whole frame was (Geometry.sensor_shape).
# The window decides no pay; what is held here is that it cannot: it is
# clamped, aligned, round every corner with room to spare, None (the whole
# frame, as before) wherever there is nothing sound to cut by, and a read off
# it gives the read off the whole frame its own parse.
_SW = (2328, 1748)
_q = [[804.0, 158.0], [1523.0, 158.0], [1523.0, 1717.0], [804.0, 1717.0]]
eq('[window] the screen\'s box, a margin round it, each edge out to a multiple of 32',
   PL.read_window(_q, _SW, 16, 32), (768, 128, 1568, 1748))
eq('[window] ...clamped to the sensor where the margin would run past it',
   PL.read_window([[2, 3], [400, 3], [400, 600], [2, 600]], _SW, 16, 32), (0, 0, 448, 640))
eq('[window] ...and a quad partly off the sensor is cut to what is on it',
   PL.read_window([[-50, -40], [300, -40], [300, 500], [-50, 500]], _SW, 16, 32),
   (0, 0, 320, 544))
eq('[window] align 1 is the box and the margin exactly',
   PL.read_window([[100.5, 200.25], [300, 200.25], [300, 400], [100.5, 400]], _SW, 4, 1),
   (96, 196, 305, 405))
_w = PL.read_window(_q, _SW)
ok_('[window] the defaults hold every corner, past the warp\'s one-pixel reach (%r)' % (_w,),
    _w and all(_w[0] + 1 <= x <= _w[2] - 2 and _w[1] + 1 <= y <= _w[3] - 2
               for x, y in _q if y < _SW[1] - 31))
ok_('[window] ...on multiples of READ_ALIGN, or the sensor\'s own edge',
    all(v % PL.READ_ALIGN == 0 or v in _SW for v in _w))
for _name, _bad in (('no quad', None), ('three corners', [[0, 0], [10, 0], [10, 10]]),
                    ('a corner that is not a number', [[0, 0], [float('nan'), 0], [9, 9], [0, 9]]),
                    ('an infinite corner', [[0, 0], [float('inf'), 0], [9, 9], [0, 9]]),
                    ('not numbers at all', 'abcd'),
                    ('a point, not a screen', [[50, 50]] * 4),
                    ('a line, not a screen', [[50, 50], [400, 50], [400, 51], [50, 51]]),
                    ('wholly off to the left', [[-900, 10], [-100, 10], [-100, 900], [-900, 900]]),
                    ('wholly below', [[10, 1800], [600, 1800], [600, 2400], [10, 2400]]),
                    ('wholly to the right', [[2400, 10], [2900, 10], [2900, 900], [2400, 900]]),
                    ('covering the whole sensor',
                     [[-10, -10], [2400, -10], [2400, 1800], [-10, 1800]])):
    eq('[window] %s: None, the whole frame copied as before' % _name,
       PL.read_window(_bad, _SW), None)
eq('[window] ...and a sensor of no size the same', PL.read_window(_q, (0, 0)), None)

# The read's corners in the frame it was handed: the same object with no
# origin (so the warp is the call it always was), moved with one.
_g0 = PL.Geometry(quad=np.array(_q, np.float32))
ok_('[window] no origin: the read warps by the very corners it froze',
    PL.framed_quad(_g0) is _g0.quad)
eq('[window] an origin moves them by the window\'s corner',
   PL.framed_quad(PL.Geometry(quad=_q, origin=(768, 128))).tolist()[0], [36.0, 30.0])
_s0 = PL.Scanner(quad=np.array(_q, np.float32))
_gq = _s0.geometry(quad=None)
eq('[window] Scanner.geometry freezes the corners it is handed, None among them',
   (_gq.quad, _s0.geometry().quad is _s0.quad, _gq.origin, _gq.sensor_shape),
   (None, True, None, None))
# Why the sensor's shape rides with the window: the share of the quad the card
# takes is measured against the frame, and against the window this quad runs
# off it on every side.
_wshape = (_w[3] - _w[1], _w[2] - _w[0])
ok_('[window] measured against the window the card\'s share would move (%.3f vs %.3f)'
    % (PL.card_share_of_quad(_q, _wshape), PL.card_share_of_quad(_q, TC.SENSOR)),
    PL.touches_edge(_q, _wshape) and not PL.touches_edge(_q, TC.SENSOR))

# ...and through a read: a squat screen (across x PHONE_ASPECT past its own
# height) is where running off the frame changes the share, so a read handed
# its window with the corner and no sensor shape would warp the card taller.
_sq = [[700.0, 200.0], [1500.0, 200.0], [1500.0, 1600.0], [700.0, 1600.0]]
_sqw = PL.read_window(_sq, _SW)
_sqf = np.zeros((_sqw[3] - _sqw[1], _sqw[2] - _sqw[0], 3), np.uint8)
_shares = []
for _shape in ((_SW[1], _SW[0]), None):
    _gs = PL.Scanner(quad=np.array(_sq, np.float32)).geometry(origin=_sqw[:2],
                                                               sensor_shape=_shape)
    PL.Scanner(quad=np.array(_sq, np.float32))._look(_sqf, 1000.0, _gs)
    _shares.append(round(_gs.card_share, 3))
eq('[window] a read of the window measures the card\'s share against the sensor, as the '
   'whole frame\'s read does, where the window\'s own shape would move it',
   _shares, [round(PL.card_share_of_quad(_sq, (_SW[1], _SW[0])), 3),
             round(PL.card_share_of_quad(_sq, _sqf.shape), 3)])
ok_('[window] ...and it would have moved (%r)' % _shares, _shares[0] != _shares[1])

if TC.available():
    def _cropped(frame, quad):
        w = PL.read_window(quad, (frame.shape[1], frame.shape[0]))
        return frame[w[1]:w[3], w[0]:w[2]].copy(), w

    _same = []
    for _label, _scr, _bx, _wd, _seed in (
            ('uber card, centred box', TC.uberx_screen(), None, 720, 1),
            ('taller card, the finder', TC.early_look_screen(), BOX, 720, 1),
            ('dd stores in shadow, evened', TC.degrade(TC.dd_stores_screen(), 'shadow'),
             TC.BOX_DD_PAY, 680, 2),
            ('narrow mount', TC.uberx_screen(), None, 600, 1)):
        _frame, _quad = mounted(_scr, _wd, _seed)
        _win, _wnd = _cropped(_frame, _quad)

        def _scan():
            if _bx is None:
                return PL.Scanner(quad=_quad)
            return PL.Scanner(quad=_quad, roi=list(_bx), card_share=_bx[3])

        _sf, _sc = _scan(), _scan()
        _gf = _sf.geometry()
        _gc = _sc.geometry(quad=_quad, origin=_wnd[:2], sensor_shape=_frame.shape[:2])
        _full = _sf._look(_frame, 1000.0, _gf)
        _crop = _sc._look(_win, 1000.0, _gc)
        _keys = ('pay', 'miles', 'minutes', 'deliverBy', 'complete')
        _pf = tuple((_full.get('parsed') or {}).get(k) for k in _keys)
        _pc = tuple((_crop.get('parsed') or {}).get(k) for k in _keys)
        eq('[window] %s: the window reads the whole frame\'s parse (%r)' % (_label, _pf), _pc, _pf)
        eq('[window] %s: ...measured to the same card share and warp height' % _label,
           (_gc.card_share, _gc.read_height), (_gf.card_share, _gf.read_height))
        eq('[window] %s: ...through the same crop' % _label,
           (_crop.get('cropFrom'), _crop.get('crop')), (_full.get('cropFrom'), _full.get('crop')))
        _a = PL.warp(_frame, _quad, _gf.read_height).astype(np.int16)
        _b = PL.warp(_win, PL.framed_quad(_gc), _gf.read_height).astype(np.int16)
        _same.append((_label, _a.shape == _b.shape, int(np.abs(_a - _b).max())))
        ok_('[window] %s: a copy of %.1f MB, not %.1f' % (_label, _win.nbytes / 1e6,
                                                         _frame.nbytes / 1e6),
            _win.nbytes < _frame.nbytes * 0.45)
    # Near, not equal: the moved quad's homography is another matrix, and
    # warpPerspective's fixed-point sampling may land a level or two apart.
    ok_('[window] the straightened screens agree to a few levels, the same size (%r)' % _same,
        all(sh and d <= 4 for _, sh, d in _same))

print(('\n%d passed, %d FAILED' % (ok, bad)) if bad
      else '\nAll %d pipeline checks passed' % ok)
sys.exit(1 if bad else 0)
