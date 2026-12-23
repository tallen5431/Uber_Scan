"""Offer card parsing — a direct port of offer-parser.js.

Both implementations run tests/fixtures/cases.json, so if this drifts from the
JavaScript the shared corpus fails. Keep the two in step when editing either.
"""

import bisect
import math
import difflib
import re

# Characters OCR routinely swaps for digits, only ever applied inside a token
# already believed to be a number.
DIGIT_FIX = {
    'O': '0', 'o': '0', 'Q': '0', 'D': '0',
    'l': '1', 'I': '1', 'i': '1', '|': '1', '!': '1',
    'S': '5', 's': '5',
    'B': '8', 'b': '6',
    'Z': '2', 'z': '2',
    'g': '9', 'G': '6', 'T': '7',
}

# Every pattern below is compiled with re.ASCII, and that flag is load-bearing
# rather than tidy.
#
# Python's \d and \b are Unicode-aware by default and JavaScript's are not, so
# the two ports of this parser — which are held to one shared corpus precisely
# so they cannot disagree — disagreed the moment a character outside ASCII
# reached them. On "$16.05 3 min (1.1 mi) away ٢٠ min (7.3 mi) trip" the Pi read
# both legs, 23 minutes, $41.87/hr; the browser matched only the first and read
# 3 minutes, $321/hr. Tesseract with -l eng emits such characters rarely, but
# "rarely" is not "never", and two screens giving one card two different
# verdicts is the failure this project spends a whole shared corpus avoiding.
#
# Not on normalize()'s whitespace pattern, which is the one place the Unicode
# reading is the correct one: JavaScript's \s matches non-breaking spaces and
# the rest, so Python's must too.
ASCII = re.ASCII

# Digits as OCR may render them. Narrow on purpose: letters like G and T are
# corrected inside a confirmed number but are too risky to match on.
DC = r'[\dOoQlIiSsBbZz]'

MONEY_STRICT = re.compile(r'\$\s*(' + DC + r'{1,4}(?:[.,]' + DC + r'{1,2})?)', ASCII)

# The fallback for a dollar sign that OCR read as an S or a 5, used only when no
# real "$" was found anywhere. It insists on cents, which every Uber payout has,
# because without that it will invent one: "E 61 St & S Rhodes Ave" came back
# from a real card as "S 4S Rhodes", and the loose pattern happily read that as
# a $45.00 offer — a confident ACCEPT on a $7 job. Guessing the currency symbol
# is already one guess; allowing a digits-only amount on top of it is two, and
# addresses are full of tokens that survive two guesses.
MONEY_LOOSE = re.compile(r'(?:^|[\s(])[$S5§]\s?(' + DC + r'{1,4}[.,]' + DC + r'{2})', ASCII)

# One payout, cut in half by the reader.
#
# The headline is the biggest type on the card and the crop's own edge runs
# through it: the space between the dollars and the cents comes back wider than
# it is, and "$18.75" arrives as "$1 8.75". find_pay then reads the largest
# dollar figure it can see, which is $1.
#
# Nine of this driver's 309 cards, four distinct offers, and the worst of them
# is an offer worth $38.52/hr shown as a red DECLINE. It is worse than a wrong
# number: some frames of the same card read the headline whole and some split
# it, so the accumulator — which keys a card by its payout — files one physical
# offer as two, and the panel alternates between two verdicts while the driver
# is looking at it. One card in the export flickers between $28.85/hr and
# $1.54/hr five times in seventeen seconds.
#
# Glued only where the card's own label follows, and that is the whole safety of
# it. A payout says what it is — "Guaranteed", "Includes expected tip" — and
# gluing on the digits alone would read "$8 5.00" on a ride card, where the 5.00
# is the driver's star rating, as an eighty-five dollar offer. That is the one
# direction this project will not go: a fabricated payout that is LARGER reads
# as a green light. With the label required it fires on all nine real cards,
# changes no payout that was already right, and matches none of the 140 texts in
# the shared corpus.
#
# Only a plain space may sit between the halves, because that space IS the
# defect: one number printed with too wide a gap. Anything else between them
# means they are two different things, and this driver's cards are full of
# stray marks that would happily glue an $8 offer into an $85 one — 60 of the
# 420 texts on file change what they match if the gap is allowed to hold junk.

# What a HEADLINE looks like, as against a figure that merely passed find_pay.
# Asked only of the figures that could be the NEXT card's headline, never of
# the payout being priced. See find_pay's `where`.
#
# A headline prints to the cent, or it is followed at once by what the card
# prints after its headline: `Guaranteed` (DoorDash), `Includes expected tip`
# (Uber Eats — the same two words PAY_SPLIT keys on), or the rider's star (an
# Uber ride, `$18 * 5.00`). "Both apps print a payout to the cent" is what this
# said first, and it is false: row 475 reads `$6 Guaranteed (incl. tip)` on all
# seven frames, and rows 374, 479, 584, 602 and 604 print `$7` or `$6` the same
# way; row 79's ride reads `$18 * 5.00` on all three. Cents alone let a
# whole-dollar card below the one being priced run into it — its legs summed
# on, its merchant and distance read as this card's — which is the fault the
# boundary exists to stop, arriving by the door built to keep map glyphs out.
#
# Measured over every frame and stored text of the week (6,616 payouts read
# off one figure): of the 124 figures find_pay accepted and did not choose, 121 print
# no cents and NONE of those 121 is followed at once by a label or a star, so
# the label keeps every map glyph and `$1` fragment out exactly as cents alone
# did. Of the 208 chosen payouts without cents, 64 carry a label or a star
# right after. The other 144 — cents lost AND something between the figure and
# its label (`$19 | Guaranteed`, `$16 Kt 5 ns Lb *497`) — are the headlines this
# still cannot see, and a second card printed that way below this one is still
# summed into it. The gap cannot be widened to reach them: row 505's map glyph
# reads `$5 | Guaranteed`, the same shape as row 314's real `$19 | Guaranteed`.
# That residue errs long, which is the side to err on: `$22.03 12 min (6.6 mi)
# 23 mins (13.1 mi) $16 19 min (12.8 mi)` reads 54 min / 32.5 mi, NO at
# $13.64/hr, where the card is $27.63/hr — a good offer missed. Letting such a
# figure cut the card instead is what put row 2's `$ 3` between its own two legs
# and $188.10/hr on the panel. The week holds no second card without a label or
# cents (row 410's `$6.53` is its only one).
#
# ...and DoorDash's newer card, which prints its label as `incl. tips` right
# after the figure (`$14.10 incl. tips` over `3 stops (8.7 mi) • 33 min`; the
# corpus's stops cards and testcards.dd_stores_screen draw it so) and not as
# "Guaranteed" or "Includes". `includ` never matched `incl.`, so a whole-dollar
# card of that shape — `$14 incl. tips` — was a figure printed with no label:
# pay_is_printed said no, and scan_pi.unsure_payout held its read back from the
# panel until a second frame agreed (16596d3 left it open: "a whole-dollar
# DoorDash card prints 'incl. tips', which HEADLINE_LABEL does not take"). The
# word `tip` is required, and only at once: `incl. $3 tip` is Uber's chip
# (PAY_PART) and starts with a dollar figure, not the word, so `$14 incl. $3
# tip` is unlabelled as before. The colon is the reader's point, as in the
# rendered Exclusive card's `Guaranteed (incl: tip)` (rpi/test_loop.py).
#
# A label only ever says how a figure was printed; it never chooses one, joins
# one or lets one through. CENTS_LOST is asked of the same figure on its own,
# so `$14:10 incl. tips` is still cents lost and no payout at all. Measured
# over the 667 distinct texts in cases.json and sequences.json before this
# rule's own cases (373 with a dollar sign): none moves — no payout, minutes,
# miles, place or `printed` flag — because every `incl. tips` card in them
# prints its cents. Both ports give the same `printed` answer on all 677 with
# those cases (cases.json's `printed` section holds the edges).
CENTS = re.compile(r'[.,]' + DC + r'{2}$', ASCII)
# ASCII like its neighbours: without it Python's \b counts an accented letter
# as part of a word and JavaScript's does not, so "incl. tipsé" was a label to
# one port and not the other — one figure printed on one rig and held on the
# other, over the same text.
HEADLINE_LABEL = re.compile(r'\s*(?:guarant|includ|incl[.,:]?\s?tips?\b|\*)',
                            re.IGNORECASE | ASCII)

# The label a headline is printed over, and the stretch under it where no
# figure is the pay.
#
# Uber prints its payout over a label — "$9.09 / Guaranteed (incl. tip)",
# "$14.48 / Includes expected tip" — and DoorDash beside one, "$7.50
# Guaranteed (incl. tips)", "$14 incl. tips". Under the label Uber keeps adding
# chips: "+$0.50 included", "+$2.39 included for priority", and on 17 Nov
# "$1.68 Boost+ included", which was the pay of every offer that evening.
# c05858f taught PAY_PART that one shape, and each shape so far has been
# learned the same way, after a shift of wrong verdicts: the next chip with a
# word nobody has listed — "$9.09 / Guaranteed (incl. tip) / $11.68 Turbo
# included" — is the largest figure on the card, and was the pay.
#
# So the card's own layout decides, as PAY_CHIP's grammar does: a figure after
# a headline label and before the journey under it (the first "min", "mi" or
# "hr" past the label) is a part of the pay, never the pay, unless a label
# follows it at once (HEADLINE_AFTER: the next card's headline over its own;
# "at once" allows three of OCR's marks or lone letters between, "$6.63 J /
# Guaranteed"). The same test says whether the payout a read chose is the
# card's labelled headline (find_pay's `labelled`, parse's `payLabelled`).
# With the headline cut off by the box, "Guaranteed (incl. tip) / $1.68 <any
# word> included / 20 min" has no payout, and the panel says so.
#
# Only that stretch. A figure BEFORE the label is a candidate as it always was,
# whatever the reader put between it and the label: row 505's "$11.47 z / £ |
# 5 $5 / | Guaranteed" keeps its $11.47 (the $5 stands at the label and is
# smaller), and DoorDash's "This offer $9.40 / $6.10 Guaranteed" its $9.40. A
# figure past the journey is the next card's, which one_card bounds: row 410's
# $24.05 ride under a $6.53 card's "Includes expected tip … 36 min". Measured
# over the 708 distinct texts in cases.json and sequences.json, no payout,
# minutes, miles, place or `printed` flag moves, in either port. The star is
# not a word that opens the stretch, because a ride card prints no word: it
# only ever says the figure before it is a headline.
HEADLINE_WORD = re.compile(r'guarant|includes?\s*expected|incl[.,:]?\s?tips?\b',
                           re.IGNORECASE | ASCII)
HEADLINE_AFTER = re.compile(r'(?:\s*(?:[^\w\s$]|[A-Za-z](?![A-Za-z]))){0,3}?\s*(?:'
                            + HEADLINE_WORD.pattern + r'|\*)', re.IGNORECASE | ASCII)
HEADLINE_ZONE_END = re.compile(r'\d\s*(?:m[il1|]n|mi\b|hrs?\b)', re.IGNORECASE | ASCII)

# A split headline joined to $100 or more competes as a candidate but is not
# a PRINTED payout: it is held off the panel until a second frame reads it the
# same (scan_pi.unsure_payout), and a found crop's read is refused for it.
# Under $100 a join ("$1 2.50" for $12.50) only ever restores a figure the
# card printed whole; at $100 the first half is a whole extra digit, and the
# join that made the rule necessary was a chip's "+$1" stuck to a $12.50
# headline for $112.50, green. The chip rule below refuses the chips it can
# see; one it cannot ("$1 11.47 Guaranteed" with the chip's words lost) still
# joins, so the size of the figure is what keeps a single frame from putting
# it on the panel. Measured over the 768 distinct texts in cases.json and
# sequences.json: 15 hold a split join, and the only answer that moves is
# that invented "$1 11.47" card's `printed`, in both ports.
JOIN_UNSURE_AT = 100

PAY_SPLIT = re.compile(
    r'\$\s*(' + DC + r'{1,3})\s+(' + DC + r'{1,2}[.,]' + DC + r'{2})'
    r'\s*(?=guarant|includ)',
    re.IGNORECASE | ASCII)

# ...and the other place the reader cuts it: between the dollars and the
# cents. "$12.68" came back as "$12 6 8" and "$12.78" as "$12. 78" on the
# 12 Oct shift, and MONEY_STRICT read both as $12.00. Two real digits, the
# second of them optionally a space away, and nothing after them that makes
# them a number of their own: not a decimal point, not a third digit even a
# space away — "$1 1 1 5" is $11.15 cut three times, and joining two of its
# pieces gave $1.11 — and not a unit: "$12 68 min" is a payout beside a
# duration, not $12.68. Measured over the 23,693 distinct texts on file, this
# moves 15 texts of 7 payouts, each from a whole dollar up by under a dollar
# ($12 to $12.68 and $12.78, $11 to $11.35, $10 to $10.77, $6 to $6.15, $5 to
# $5.50, $4 to $4.20), and every one of those offers was journalled at the
# whole dollar: the cut reading won its window each time.
#
# ...nor a count: "$7 12 items (12 units)" is a whole-dollar card whose label
# did not read, followed by its item line, and it was journalled at $7.12, a
# figure the card never printed, while the next frame that read the label
# keyed the same card at $7 (invented, both ports). Items, stops, units and
# orders are what a card counts right after the money; none is cents.
PAY_CENTS_SPLIT = re.compile(
    r'\$\s*(' + DC + r'{1,3})[.,]?\s+(\d)\s?(\d)(?![.,])(?!\s?\d)(?!\s*m(?:i|[il1|]n))'
    r'(?!\s*(?:items?|stops?|units?|orders?)\b)',
    re.IGNORECASE | ASCII)

# ...and the cents the card printed and the reader did not: a decimal point
# with nothing after it, or a mark where the point should be with the two
# digits still behind it. Asked at the end of a whole-dollar figure
# MONEY_STRICT took (one with cents of its own is not asked).
#
#     $4. io 1          $4.21, the cents gone to an all-dark frame
#     $4:21   $4°21     $4.21, the point read as a colon or a degree sign
#     $16".l87          a mark in the way, the point and the cents behind it
#     $7 .09            $7.09, a space read in front of the point
#
# MONEY_STRICT stops at the point or the mark and hands back the dollars, and
# that was the payout: $4.00 for a $4.21 card, a whole reading and a figure
# no card printed. Rendered (the 1,076 frames rpi/testcards.py draws — every
# taller-card screen in three palettes, with and without the map, under seven
# degradations at three widths, and the rest), it was 6 of the 8 wrong
# payouts counted against a known figure: the Uber Eats Exclusive card under
# banding and all-dark, as $4.00 — and under banding at 680 and 760 the same
# $4:21 or $4°21 on every one of five sensor seeds tried, so the two frames
# of a read agreed with each other, locked, and the card was journalled and
# spoken at $4.00 (rpi/test_loop.py, "a payout whose cents did not read").
# And a ninth the count had left out (its set was not scored): the Shop &
# Deliver card's $7.09 read `$7 .09`, so $7.00, rolled two degrees at 600px,
# on 4 of 5 seeds. Such a figure is a payout the reader SAW and could not
# read, so it is refused, not mended: a mark and two digits
# could as well be a time behind a map glyph ("$4:21 PM"), and a guess at the
# cents is the fabricated figure this rule exists to stop.
#
# Refused by find_pay as the largest figure only. It still competes: a larger
# figure ($12.34 with a stray "$5." beside it) still wins, and a smaller one
# never wins in its place — the headline is the largest figure, so whatever is
# below a headline whose cents were lost is a chip or a glyph, not the payout.
# So this can only ever take a payout away, never put a different one there.
# `$12. 78` is not lost: PAY_CENTS_SPLIT joins it to $12.78, which outranks the
# $12 this refuses. Over the 366 distinct texts with a dollar sign the shared
# corpus held (cases.json and sequences.json), no payout moves but its own
# `$16".l87`, whose case was already named "a payout with a stray mark in it
# is refused, not half-read" and expected the half-read $16.00.
#
# Not the rider's star, which follows a whole-dollar ride at once ("$18 *
# 5.00", HEADLINE_LABEL), and not two digits that are a leg's minutes ("$19|20
# min" is a whole-dollar card glued to its leg, as PAY_CENTS_SPLIT refuses
# "$12 68 min").
CENTS_LOST = re.compile(
    r'[.,](?!' + DC + r')'
    r'|(?:[^\w\s$.,*]{1,2}[.,]?|\s+[.,]\s?)(?:\d' + DC + r'|' + DC + r'\d)(?!\d*\s*m(?:i|[il1|]n))',
    re.IGNORECASE | ASCII)

# A component of the payout, printed beside it, and never the payout.
#
# Uber puts a chip under the headline — "+$0.50 included", "+$2.39 included for
# priority" — saying what part of the total came from where. find_pay takes the
# LARGEST dollar figure on the card, on the stated reasoning that "the offer
# headline is the largest dollar figure; promo lines are smaller". That premise
# holds until the chip loses its decimal point, which is the first thing a
# decimal does through a lens.
#
# On this driver's own shift, "+$050 included" was read as FIFTY DOLLARS twice,
# on cards whose real payouts were $13.08 and $21.06, and both were rated
# **ACCEPT** — $71/hr and $68/hr. Nothing caught them: the sane-rate ceiling
# only fires above $200/hr and these sat comfortably under it. A third card read
# "+$170 included" over a real $12.05 and was only caught because $170 over nine
# minutes is $1133/hr. Eight cards in 309 took a chip as the payout.
#
# Decided by the card's own grammar, like LEG_TAIL: a PLUS, an amount, and the
# word the card prints to say what the amount is, with nothing in between. That
# last part is what keeps it off the headline, which reads "$11.42 Guaranteed
# (incl. tip)" — "incl" is there too, but "Guaranteed" sits in the way. Verified
# against all 309: three cards recover their true payout and no card loses one.
#
# The other five stop reporting a chip as the payout and report NO payout, which
# is the right answer. Their real headline never made it through the OCR at all,
# so the reading is incomplete, the panel says so, and the accumulator keeps
# looking. A rate of -$7/hr worked out from a $1.85 priority chip is not a
# smaller error than that; it is the same error wearing a number.
#
# `DC` is itself a character class, so it is spliced in as an alternation rather
# than nested inside brackets — Python warns about `[[\d...].,]` and JavaScript
# reads it as a different class altogether, which is exactly the kind of silent
# disagreement between the two ports this corpus exists to catch.
#
# The amount may arrive in two pieces, for the same reason a headline can: see
# PAY_SPLIT. A chip that reads "+$5 0.00 included" over a real $13.08 headline
# is the same fifty-dollar lie as "+$050 included", so the chip has to cover
# the split form too — otherwise the rule that puts split numbers back together
# would hand it back as the payout.
PAY_CHIP = re.compile(
    r'\+\s*[$S5§]?\s*((?:' + DC + r'|[.,])+(?:\s(?:' + DC + r'|[.,])+)?)'
    r'\s*incl(?:uded)?\b',
    re.IGNORECASE | ASCII)

# ...and the same for the other things a card says a part of its pay came from:
# a tip, a promotion, a boost, a surge, a bonus, an extra, DoorDash's Peak Pay.
#
# Where the headline is in the text, these never mattered — it is the largest
# figure. Where it is NOT, the largest figure left is one of these, and it was
# taken as the payout. A card taller than the drawn box, rendered the way the
# 8 Oct Early-look card was drawn, with the headline cut off by the box and
# "Includes $3.00 tip" under it inside the box, read $3.00 and PASS at $5.1/hr
# on 8 of 8 frames (dark and light, four mount widths); "+$2.00 promo" in the
# same place read $2.00, PASS at $3.4/hr, on 8 of 8. A confident wrong number,
# the worst thing the panel can show, and it predates the card finder: the box
# alone did it, and the finder was never asked because the read had a payout.
# "+$2.00 Peak Pay" there did the same, $2.00 at $3.4/hr on 8 of 8. ("Busy +
# Peak Pay", the banner on fourteen of the week's offers, prints no amount and
# is none of these.)
#
# Decided by grammar, as PAY_CHIP is: a figure is one of these when the card
# says so around it, in one of six shapes —
#
#     +$2.00 promo     +$1.50 Boost+        a plus, the figure, the word
#     Boost +$3.00                          the word, then a plus and figure
#     Includes $3.00 tip    incl. $3 tip    "includes" right before, the word after
#     Surge $1.50 extra                     the word before, "extra" after
#     $1.68 Boost+ included                 the figure, the word, "included"
#     $2.28 Turbo included                  ...any one word, "included" in full
#
# The fifth is Uber's Boost+ card of 17 Nov 2026 (the owner's snaps, 19:00):
# "$9.09 / Guaranteed (incl. tip) / $1.68 Boost+ included". The card is taller
# than the ones before it, so the drawn box most often held the line under the
# headline and not the headline, and every offer of the evening read its boost
# as its pay: $1.33, $1.45, $2.01, $2.42, $2.63, each a PASS near $4/hr. With
# the headline in the read it was right ($6.63, $9.09); with it out, the
# reading now has no payout and the panel says CHECK THE PHONE.
#
# ...and the sixth is the fifth for any one word that is not the headline's own
# label, "included" spelled out: Uber names a chip after whatever it is
# selling that month, and a read cut below the headline AND its label has no
# HEADLINE_WORD to stand in for (a ride card prints none). "$2.28 Turbo
# included" over a lost headline is no payout, where it was $2.28 at $15/hr.
# Not "Guaranteed included" or "Includes included": a figure before the label
# is the headline. No corpus text moves.
#
# — never by a word on one side alone. A headline is followed by its label,
# "$14.48 Includes expected tip" and "$11.42 Guaranteed (incl. tip)", and one
# card in the corpus prints "$16.05 Promo" with no plus; none of those has the
# word and the figure in any of these shapes, and none of the corpus's
# texts moves. The figure is refused, not the card: with no headline left the
# reading has no payout, and the panel says so, as for a chip with no
# headline. The same figures stop counting as a second card in a found crop
# (payout_figures), which refused a rescued Early-look card printing any of
# them on 8 of 8 frames — see rpi/README.md, A card taller than the card box.
# A figure outside the four shapes — "Tip $3.00" with nothing after it — is
# still a figure, and still a candidate.
PART_WORD = r'(?:tips?|promo(?:tion)?s?|boost|surge|bonus|extra|peak\s*pay)\b'
PART_AMOUNT = r'[$S5§]\s*(?:' + DC + r'|[.,])+'
PAY_PART = re.compile(
    r'\+\s*' + PART_AMOUNT + r'\s*' + PART_WORD
    + r'|\b' + PART_WORD + r'\s*[:\-•]?\s*\+\s*' + PART_AMOUNT
    + r'|\bincl(?:udes?|uded|\.)?\s*' + PART_AMOUNT + r'\s*(?:expected\s+)?' + PART_WORD
    + r'|\b' + PART_WORD + r'\s*' + PART_AMOUNT + r'\s*extra\b'
    # (Seven characters at most: unbounded, a 4 kB run of "S" — a lookalike
    # of both "$" and a digit — took 459 ms; test_parser holds 50.)
    + r'|[$S5§]\s*(?:' + DC + r'|[.,]){1,7}\s*' + PART_WORD + r'\s*\+?\s*incl(?:uded|\.)?\b'
    + r'|[$S5§]\s*(?:' + DC + r'|[.,]){1,7}\s*(?!guarant|includ|incl\b)[A-Za-z]{3,12}\s*\+?\s*included\b',
    re.IGNORECASE | ASCII)

# The minute unit has to be spelled out. It was once allowed to be a bare "m",
# and on a map full of street names that turns any two letters into a journey:
# "ZIM" out of the road texture became a 21-minute leg, which is enough to make
# a screen with no offer on it look like an offer. The "i" may still be a
# lookalike, because that is one guess inside a word already confirmed.
# A leg's two numbers sit side by side, and the card decides which comes first.
#
# This used to read time-then-distance only, because that is what the older card
# printed: "23 min (8.4 mi) trip". The card this driver is mostly shown now
# prints the other way round —
#
#     $7.50 Guaranteed (incl. tips)  8.0 mi + 25 min  @ Pickup Crumbl
#
# — and against that, LEG matched "25 min" alone. The leg came out with a time
# and no distance, the distance arrived separately through LONE_MILES, and the
# whole per-leg machinery went past it: 142 of 604 cards on file.
#
# It is not only the parse that suffers. accumulate.py matches a leg to a slot
# on EITHER its time or its distance agreeing, and a leg with no distance has
# only the one signal — exact equality of minutes. One frame reading "28 min" as
# "26 min" then lines up with nothing, `_is_a_different_card` calls it a
# replacement, and the window resets. Measured on one real card read sixteen
# times over 45 seconds: five separate offers filed, for one card the driver was
# looking at once. Across the driver's journal, 90 cards were filed more than
# once — 104 surplus rows, 7.6% of it.
#
# So the rule is adjacency in EITHER order, and the glue is the card's own
# bullet: at least one non-space non-word glyph, at most three. Measured over
# the 604: every distance-then-time pair on file is joined by punctuation
# ('+', '-', '«', '+-'), never by a bare space and never by more than three
# glyphs. A bare space is two things next to each other rather than one printed
# line, which is what keeps "$16.05 Promo 4.8 mi 25 min away" from claiming the
# promo's distance. Brackets are excluded from the glue because a distance the
# card closed a bracket on belonged to what came before it.
#
# A distance followed by the map's charger badge is the badge's, not the job's:
# "4 mi from fast charger". Written once, for LEG and LONE_MILES both. It was
# `(?!\s*from)` in each, which refuses ANY word that begins "from" — and an Uber
# Eats card prints the merchant on the line under its distance, so an Est.
# delivery card from `From The Earth Brewing` lost its distance, and with it
# its mileage cost and its wholeness: $28.96/hr uncosted and never spoken,
# where the card is $23.80/hr. Measured, the badge is the only thing
# that follows a distance and "from" anywhere in the owner's 6,657 frames and
# stored texts or the corpus's texts: 476 readings, every one `from f…` —
# `from fast charger` 471 times, `from fast g` 3, `from f 5` and `from fast
# charging` once each, and never with a capital F. So `from f` is the badge,
# and a name that begins "From F…" right under the distance is the one shape
# this still refuses.
NOT_THE_CHARGER = r'(?!\s*from\s+f)'

# A whole hour, printed with no minutes: Uber's `1 hr (21.1 mi) total`.
#
# LEG wanted a minutes token after every hour unit, so a card that takes
# exactly an hour had no leg at all: a payout, a distance no leg claimed, and
# no journey. Every frame of such a card reads that way, so no other frame
# supplies it and the card never reaches the journal. The rig's 400 kept
# unread pictures (20 Oct-12 Nov) hold five such cards, each read cleanly —
# `© 1hr (21.1 mi) total` and the like, every one an Uber Eats or Shop &
# Deliver card the picture shows as `1 hr (… mi) total` — and four more whose
# hour did not read (`Lhr (`, `1Lhr(`), which stay refused like any hour that
# is no number.
#
# Narrow on purpose: the unit spelled `hr` or `hrs` with the bracket opening
# straight after it, and find_legs keeps such a leg only with an hour that has
# a real digit and is a number, and with the distance read inside the bracket.
# A bare "1 hr" anywhere else is not a leg. An empty match by itself: the
# hours group and the distance around it are what LEG captures.
HOUR_ONLY = r'(?:(?<=hr)|(?<=hrs))(?=\s*\()'

LEG = re.compile(
    r'(?:(' + DC + r'{1,3}(?:[.,]' + DC + r'{1,2})?)\s*m(?:i|ile|iles)\b'
    r'\s*[^\s\w()]{1,3}\s*)?'
    r'(?:(' + DC + r'{1,2})\s*h(?:r|rs|our|ours)?\s*)?'
    # ...or no minutes at all, where the card printed a whole hour: "1 hr
    # (21.1 mi) total". See HOUR_ONLY: the minutes group is then empty, and
    # find_legs takes such a leg only with a number of hours and the distance.
    r'(?:(' + DC + r'{1,3})\s*m[il1|]n(?:s|ute|utes)?\b|' + HOUR_ONLY + r')'
    # ...and the trailing distance is not a badge's: "20 min trip 4 mi from
    # fast charger" with the trip's bracket lost. LONE_MILES has refused the
    # badge since it was written; this window did not. See NOT_THE_CHARGER.
    # ...and an Uber add-on's plus inside the bracket, "+14 min (+ 4.1 mi)
    # total": without it the leg ended at "min", the tail after it began
    # "(+ 4.1 mi) total" and was cut at its distance, and every add-on card
    # lost its store and its destination (the owner's 22 Oct add-on, no
    # dropoff and no pin). The distance itself was read by LONE_MILES, which
    # is why nothing else showed it.
    r'(?:[^(\d]{0,6}\(?\s*\+?\s*(' + DC + r'{1,3}(?:[.,]' + DC + r'{1,2})?)\s*m(?:i|ile|iles)\b'
    + NOT_THE_CHARGER + r'\s*\)?)?',
    re.IGNORECASE | ASCII)

# DoorDash's newer card brackets the distance and counts the stops in front of
# it, then puts the time after the card's bullet:
#
#     $7.75
#     3 stops (7.8 mi) · 30 min
#
# LEG refuses a bracket as glue (see above), so it matched "30 min" alone and
# the "(7.8 mi)" was left as a distance no leg claimed — `shortATime`, never
# whole. All 21 DoorDash offers of the 12 Oct shift read that way: pay, miles
# and minutes all right, `complete`, and every one journalled whole=0.
#
# So the bracket is allowed here and only here, where it closes on the card's
# own word for the stops. Measured over the 23,693 distinct texts of the
# journal on file: every bracketed distance followed by a bullet and a time
# has `stops` (or a misread of it) in front — `stops` 1,089, `2stops` 6,
# `_scops` 1, `ps` 1, 1,097 readings — and none is an Uber leg. The bullet
# read as `-` 679 times, `«` 272, `+` 112, `»` 16, `*` 2, and as two glyphs
# (`+»`, `-«`, `«-`, `»«`) 16 times. Anchored at the
# end, because it is asked of the text just before a minutes token LEG found.
STOPS_LEAD = re.compile(
    r'[A-Za-z_]{0,3}ps\s*\(\s*(' + DC + r'{1,3}(?:[.,]' + DC + r'{1,2})?)'
    r'\s*m(?:i|ile|iles)\b\s*\)\s*[^\s\w()]{1,3}\s*\Z',
    re.IGNORECASE | ASCII)
# ...and how many stops the card says, kept as the card printed it. Real digits
# only: it is a count shown to the driver, not a figure anything is priced on.
STOPS_COUNT = re.compile(r'(?:^|[^\d])(\d{1,2})\s*stops?\s*\(', re.IGNORECASE | ASCII)

# ...and the number in front of it has to contain a real digit. "SI min" is two
# guesses stacked, and stacked guesses are how noise becomes data.
HAS_DIGIT = re.compile(r'\d', ASCII)


# ...except where the hour beside it already has one: `1hrO min`.
#
# DoorDash prints an hour-long job as "3 stops (11.8 mi) · 1 hr 0 min", and on
# 16 Oct the reader gave it back as `3 stops (11.8 mi) - 1hrO min`, the zero an
# O. The minutes token had no real digit, so the leg was refused, the bracket
# was a distance no leg claimed (`shortATime`), the reading was a payout with
# no journey — and of the 100 unread pictures kept 12-17 Oct it is the one real
# offer that no other frame read: the card never reached the journal.
#
# The rule above refuses "SI min" because a digitless token is two guesses
# stacked: that it is a number at all, and which number. Behind an hour unit
# whose own number has a real digit the first guess is already answered — the
# line IS a duration, `1hr` says so in a digit — and what is left is the one
# lookalike DC exists for, inside a number already confirmed. Nothing is
# supplied that the card did not print: the O is where the 0 was.
#
# Two limits, both the card's own grammar rather than a tuning:
# - an hour unit with a number in front of it. That number's real digit is not
#   asked here because find_legs asks it of every leg straight after (`l hr`
#   is refused, and so is `1Lhr`, a number that is not one): two digitless
#   numbers would be two stacked guesses again, and they never get this far.
# - the minutes under sixty. An hour-and-minutes duration never prints 60 or
#   more in its minutes slot: `1hr lO min` (10) is the card, `1 hr BB min`
#   (88) is not.
#
# Measured over the 12,735 distinct texts of the rig's journal (16 Aug-17 Oct
# 2026): an hour unit in front of a digitless minutes token occurs twice,
# `lLhrll min` and `S Hi min`, both with a digitless hour too, so the rule
# moves none of them. Its one case is the unread picture's.
def hour_vouches_for_minutes(hours_token, minutes):
    return hours_token is not None and 0 <= minutes < 60

# An hour unit sitting immediately in front of a leg whose hours group matched
# NOTHING: `Thr 21min`. See find_legs, which refuses such a leg.
#
# `\Z` and not `$`, and the difference is not cosmetic: Python's `$` ALSO
# matches just before a trailing newline, while JavaScript's does not. Written
# with `$` the two ports disagree on any text handed straight to find_legs with
# a newline between the hour word and the minutes — Python refusing a leg that
# JavaScript keeps. parse() does not reach that case, because normalize() has
# already turned the newlines into spaces before find_legs is called; this is
# for the callers that have not.
#
# `the` is in that list because the OCR puts it there, and this was found by
# the row the first version of this guard did NOT repair. Row 961's card reads
# `11.5 mi + 1hr 11 min` — 71 minutes. Four of its seven frames render the hour
# as `Thr`/`thr` and are refused; two render it as `the`, matched nothing, kept
# their 11-minute vote and won the consensus. The rig filed 11 minutes at
# $49.36/hr against a target of 25 — a green ACCEPT, spoken aloud, on a job
# worth $7.65/hr net.
#
# It is a common English word and that is the risk, so it was measured rather
# than assumed: across the owner's 5,491 frames and the corpus's 314 texts,
# `the` sits in front of a minutes token exactly twice, both of them row 961's,
# both in the same `<miles> mi+the <minutes> min @ Pickup` shape. These cards
# are not prose. If a card ever does print "the" before a duration in earnest,
# this refuses that leg and the next frame supplies it — the same cost the
# clause already carries.
#
# Measured on the text find_legs is actually handed, which is the normalized
# text: the rule refuses 23 legs across the owner's 5,491 frames and 0 of the
# corpus's 314 texts.
HOUR_UNREAD = re.compile(r'(?:h(?:r|rs|our|ours)[a-z]{0,2}|the)\.?[ \t]*\Z',
                         re.I | ASCII)

ITEMS = re.compile(r'(' + DC + r'{1,3})\s*items?\b', re.IGNORECASE | ASCII)

# --- the shape a delivery card uses instead of a duration ---------------------
#
# Uber states a journey as legs: "19 min (8.5 mi)". DoorDash does not state a
# duration at all. It gives a deadline — "Deliver by 7:15 PM" — a distance on
# its own, and the merchant. Three real cards off a driver's phone parsed to
# nothing at all: no minutes, so no legs; no legs, so no miles; and with no
# minutes the offer is incomplete, gets no verdict, and never reaches the
# journal. Every DoorDash offer that driver was shown was invisible to the rig.
#
# The deadline is the honest denominator for one of these. It is not the drive
# time — it is how long the job occupies the driver, waiting at the counter
# included, which is the thing an hourly rate is supposed to divide by.
#
# Uber prints one too now, and the rig could not see it. An Uber Eats "Early
# look" card off this driver's phone, as the phone showed it:
#
#     Early look • Order in progress
#     Delivery  $14.48  Includes expected tip
#     Est. delivery 4:15 PM • 8.6 mi
#     Dave's Hot Chicken (1985 Vosk Parkway NW, STE 100)
#     Foothill Trl & Farrowdene Dr, Harrowen
#     Matching may take longer
#
# A time of delivery, where every Early look card in the owner's week prints a
# duration — "27 min (7.3 mi) total". The phone's clock read 3:45 PM, so the
# job takes thirty minutes, and the driver's own description of what to do with
# the card is the subtraction rate() already makes for DoorDash. What the rule
# lacked was the wording: the card parsed to $14.48 and 8.6 miles with no
# deadline and no places, so it was incomplete, got no verdict and never
# reached the journal. Reworded to "Deliver by", the same card read 975 and,
# at 945 against a $25 line and 30c a mile, $23.80/hr CLOSE CALL.
#
# So this rule is widened rather than joined by a second one: two rules for
# "when is this due" would answer differently the first time either was
# touched. The OCR variants are the ones this reader already makes of the same
# glyphs elsewhere — the full stop after "Est" lost ("Est delivery"), read as
# a comma ("Est, delivery") or with the space after it lost ("Est.delivery"),
# which on the same cards' "incl. tip" happens on 289, 20 and 21 of the week's
# 5,116 readings; the space before PM lost; the colon read as a dot — and the
# rig's own reading of the card was "Est. delivery 4:15 PM- 8.6 mi". What it
# must not read: the "Delivery" badge on its own, which prints no
# time; a word that merely ends in "est" ("Fastest delivery"), which is what
# the \b is for; and any other clock time on a card. The only clock times in
# the owner's week, 29 of its 6,657 frames and stored texts, are the zone
# prompt's "+$1.00/order until 8:20 PM", which is not when anything is due.
#
# ...and the distance on the same line, as the fourth group. Uber glues it on
# with its own bullet, "4:15 PM • 8.6 mi", which is where that line ENDS: both
# ends of the job are printed after it the way they are printed after a total
# leg, and find_places reads them from there. It is not read as the distance —
# that is LONE_MILES's question, and on this card it finds the same figure —
# only as where the line stops. The decimal is optional because the reader
# drops it: row 92 of the week reads its leg `(7.7 mi)` on one frame and
# `(77 mi)` on another.
#
# The glue is LEG's, one to three glyphs that are neither space nor word, and
# it is measured on this card's own bullet, the one in "Early look • Order in
# progress": 104 of the week's 110 readings of that line render it as a glyph
# (`-` 69, `«` 16, `+` 15, `»` 2, `.` and `:` once each), and 6, on 4 rows, lose
# it to a bare space. A bare space is not glue, here as in LEG: a frame that
# lost the bullet reads the deadline and the distance and names no place, and
# the window's other frames name them. DoorDash never prints a distance there:
# it puts it before the deadline ("9.8 mi Deliver by 7:15 PM") or after the
# merchant ("Deliver by 6:39 PM Cherry Cricket 4 items 0.6 mi"), so the group is
# absent on every DoorDash card and that card's merchant is read as it always
# was.
#
# No charger-badge lookahead on it. One was copied from LONE_MILES, and the
# badge never follows a deadline; what follows this distance is the merchant's
# name, so a merchant called `From The Earth Brewing` cost the card both ends.
#
# The clock time itself is CLOCK_TIME, named so that the Trip Planner's
# "Expected by 4:18 PM" (see PLANNER_EXPECTED) is read by the same glyph rule
# rather than a copy of it: two rules for "what a time looks like through this
# lens" would answer differently the first time either was touched.
#
# ...and "Est" with its E lost and a space read into what is left: `s t.
# delivery 4:04 PM + 4.4 mi`, 12 Oct, the E eaten by the clock icon beside it.
# The card read as $8 and 4.4 mi with no deadline: incomplete, a payout with no
# journey, and its picture kept as unread. So the E is optional and the `s t`
# may hold one space, where the full stop already could be lost or a comma.
# Still a whole word (\b in front, so "Fastest delivery" and "1st delivery"
# stay out) and still only in front of a clock time. Measured over the 12,735
# distinct texts of the journal (16 Aug-17 Oct): 42 put a clock time after
# "delivery", every one behind a whole "Est" that already matched, so it moves
# none of them; that shift's later frames of the same card read it whole 4 s on.
CLOCK_TIME = r'(\d{1,2})\s*[:.]\s*(\d{2})\s*([ap])\.?\s*m\.?'
DELIVER_BY = re.compile(
    r'(?:deliver(?:ed|y)?\s*by|\b(?:e\s?)?s\s?t\s*[.,]?\s*delivery)'
    r'\s*' + CLOCK_TIME +
    r'(?:\s*[^\s\w()]{1,3}\s*(' + DC + r'{1,3}(?:[.,]' + DC + r'{1,2})?)'
    r'\s*mi(?:les?)?\b)?', re.IGNORECASE | ASCII)

# A decimal point inside a distance token, either way OCR renders it. Kept
# because the fact is lost the moment the string becomes a float: "10.0 mi" and
# "10 mi" arrive at check_distance identical, and only one of them may have its
# decimal "recovered".
LONE_DECIMAL = re.compile(r'[.,]', ASCII)

# A distance with no leg around it. Only ever consulted when no leg was found,
# so it cannot double-count an Uber card — and never the "4 mi from fast
# charger" badge, which is a fact about the map rather than about the job.
LONE_MILES = re.compile(
    r'(?<![\d.])(' + DC + r'{1,3}(?:[.,]' + DC + r'{1,2})?)\s*mi(?:les?)?\b'
    + NOT_THE_CHARGER, re.IGNORECASE | ASCII)

# Where the job goes. Two shapes, both anchored to something the card prints
# rather than guessed from free text: what follows "Pickup" on a delivery card,
# and what follows a leg's distance on a ride card.
PICKUP = re.compile(
    r'\bpick\s?up\b[\s:.-]*(.{2,60}?)'
    r'(?=\s*\(\s*\d+\s*orders?\s*\)|\s+customer\b|\s+dropoff\b'
    r'|\s+accept\b|\s+add\s+to\b|\s+decline\b|$)', re.IGNORECASE | ASCII)

# ...except where the word is not a label at all. A ride card prints "Avg. wait
# time at pickup" under the pickup address, and that "pickup" was read as the
# delivery card's own anchor: what followed it — the rest of the card — went
# into the journal as where the job went. One real shift stored the phrase
# itself as a place twice, and stored `1 min 23 min (8.4 mi) trip Jamboreeton
# Blvd, Ivyhame` as another.
#
# Checked against the text before the match rather than with a lookbehind,
# which Safari did not have until 16.4 and this parser also runs in a phone
# browser.
PICKUP_NOT_A_LABEL = re.compile(r'\b(?:at|time)\s*$', re.IGNORECASE | ASCII)

# An address as these cards write one: a junction, or a street with a town after
# it. Deliberately narrow — a line that is not clearly a place is not stored,
# because a journal full of half-read map furniture is worse than one with a
# few offers that cannot be searched by where they went.
#
# "A comma with a letter after it" was too narrow a definition of narrow. Over a
# real shift of 121 offers it admitted `a we, a oo 1 we, a in i ie. a ; . a ae
# eS My on - J ee ae` — pure sludge off the map behind the card, stored and then
# shown on the offers page as where the job went. A comma is not evidence. A
# street word is, a junction between two named things is, and so is a town: a
# capitalised word of three letters or more sitting after the comma.
#
# Three separate patterns rather than one alternation, because the town test is
# the only one that cares about case and a single regex would have to be
# case-insensitive for the street words — which is how the capital that makes
# ", Tellmoor" evidence and ", a oo" not would have been thrown away.
STREET_WORD = (r'st|street|rd|road|ave|avenue|blvd|bivd|pkwy|parkway|dr|drive|'
               r'ln|lane|way|ct|court|hwy|highway|pl|place|ter|terrace|cir|'
               r'circle|trce|trail|trl|spgs|springs|county')
PLACE_STREET = re.compile(r'\b(?:%s)\b' % STREET_WORD, re.IGNORECASE | ASCII)
PLACE_JUNCTION = re.compile(r'[A-Za-z]{3}.*\s&\s.*[A-Za-z]{3}', ASCII)
PLACE_TOWN = re.compile(r',\s*[A-Z][A-Za-z]{2,}', ASCII)
PLACE_WORD = re.compile(r'[A-Za-z]{3}', ASCII)
# The last line of an address the card wrapped: its last word and its town.
# See _the_route_line.
PLACE_LAST_LINE = re.compile(r'[A-Za-z]{1,4}\s*' + PLACE_TOWN.pattern, ASCII)


def looks_like_a_place(value):
    """Is this an address, or is it the map it was printed on?"""
    if not PLACE_WORD.search(value or ''):
        return False
    return bool(PLACE_STREET.search(value) or PLACE_JUNCTION.search(value)
                or PLACE_TOWN.search(value))

# Words a card puts near a place that are not part of its name.
#
# `total` joins them because a shop card prints "34 min (3.6 mi) total" and the
# merchant's name straight after it, so the leg tail begins with the word: 5 of
# one shift's addresses were stored as "total Five Guys (3450 Vosk Pkwy. NW)".
#
# `away` and `trip` are here for the same reason: an Uber ride card writes
# "5 min (1.2 mi) away" and "20 min (7.3 mi) trip", so the word sits between the
# leg the address hangs off and the address itself.
PLACE_JUNK = re.compile(
    r'^(?:pickup|dropoff|customer|accept|decline|add\s+to\s+route|'
    r'deliver(?:ed|y)?\s*by.*|verified|exclusive|guaranteed|tota?l|away|trip)'
    r'\b[\s:.-]*', re.IGNORECASE | ASCII)

# ...and where a place *ends*. PLACE_JUNK only ever trimmed a prefix, so every
# word the card prints after an address rode along with it into the journal. The
# commonest by far is Uber's own "Avg. wait time at pickup", which sits directly
# under the pickup address: it was on 25 of one shift's 60 stored places, and
# what the offers page showed was `Vosk Pkwy NW, Ivyhame Avg. wait time at
# pickup; Belvan Rd, Harrowen` — an address a driver reads as not-an-address.
#
# A pipe ends one too. It is never in a street name and it is what the card's
# own dividers and its bottom icon row come back as.
#
# The charger badge is spelled out on its own because it is the one entry here
# that is a word STEM. Inside the `\b(?:...)\b` group, `fast\s*charg` can never
# match "fast charger": the closing boundary has to fall between "charg" and
# "e", and there is no boundary there. So the one badge that appears on the very
# cards this stopper was written for — `Hollowmere Blvd SE, Solvane 4, 7 mi from
# fast charger` — walked straight past it, and the address a driver reads to
# recognise the job months later has a charger advert stapled to the end of it.
# Three of one shift's 210 cards.
#
# `matching` is Uber Eats' "Matching may take longer" chip, printed under the
# destination on an Early look card — 124 of the owner's 6,657 frames and
# stored texts, on 27 rows. Where the address ended at its town the town rule
# stopped short of it; where the town did not read, nothing did, and row 6 went
# into the journal with its dropoff as `Hwy NW &N @ Matching may take longer`.
# Riding along, it also cost readings their destination outright: an address
# with the chip still on the end is over MAX_PLACE and keep() refuses it. That
# happened on six rows (88, 419, 421, 423, 484, 487), and on 421, 423 and 487
# to every reading, so the journal row named the merchant and nowhere to go.
#
# ...and it had been deciding where a piece split. With the chip on, two
# pieces were over the cap and the junction seam below cut them: row 914 inside
# its address (`Tellmoor` / `State University Rd NW & …`), which now stores
# whole, and row 86 at its merchant's bracket. Without the chip row 86 stored
# `(Dorvan) Rook Creek Xing & River Run Dr, Dorvan` as its PICKUP — the shape
# the panel's first reads of rows 643, 891 and 904 already had, where the
# card's route line reads as a pipe in front of the merchant's branch. That
# pipe is no longer a divider; see _the_route_line.
#
# `match` is the same card's accept button, which `accept` is on every other
# card. No frame of the week reads it, and the rig's own reading of the Est.
# delivery card has an `o` where it stands, but the phone shows it directly
# under the chip.
#
# `includes` and `early look` are the rest of that card's furniture, which
# the Est. delivery card prints above its deadline line: "Includes expected
# tip", which `included` never matched, and the "Early look" badge. No reading
# of the week puts either after a place, so they move nothing there; a reader
# that scrambles the line order — row 6's did — would have stored
# `…, Harrowen Includes` and `…, Harrowen Early` as the town.
PLACE_TAIL = re.compile(
    r'(?:\|'
    r'|\bfast\s*charg'
    r'|\b(?:avg|wait\s*time|add\s+to\s+route|accept|decline'
    r'|verified|exclusive|guaranteed|includ(?:ed|es)|customer|dropoff|orders?'
    r'|match(?:ing)?|early\s*look)\b)',
    re.IGNORECASE | ASCII)

# The card's bottom bar — a row of icons — comes back as one and two character
# scraps: `Tellmoor 4`, `Harrowen %`, `Ivyhame ¥`, `Tellmoor 2c 4`. Stripped a
# token at a time from each end, because they arrive in runs.
#
# Two lists, not one. `S Main St NW` starts with a real single letter and
# `Chick-fil-A (2555 Dorvan Highway) s` ends with a false one, so a compass
# point is worth keeping at the front and not at the back. Length is the test
# rather than shape: "Papa John's Store 3317" ends in a number that belongs to
# it, and four characters is not a scrap.
PLACE_TRAIL_KEEP = frozenset(('nw', 'ne', 'sw', 'se', 'st', 'rd', 'dr', 'ct',
                              'ln', 'pl', 'ga'))
PLACE_LEAD_KEEP = PLACE_TRAIL_KEEP | frozenset(('n', 's', 'e', 'w'))
# ...but only as the card prints a compass point, a capital. The owner's card
# of 12 Nov read its route line's dot as a lowercase "s" on a line of its own,
# over "<Name> Blvd SW & <Name> St SW, Solvane", and the held end, the panel's
# big title and the NucBox's question all began "s <Name> Blvd": a lowercase
# n, s, e or w standing alone in front of a place is a scrap like any other.
PLACE_LEAD_COMPASS_SLIP = frozenset(('n', 's', 'e', 'w'))


def _lead_scrap(token):
    """_scrap at a place's front: PLACE_LEAD_KEEP, a compass letter kept
    only as a capital (PLACE_LEAD_COMPASS_SLIP)."""
    return _scrap(token, PLACE_LEAD_KEEP) or token in PLACE_LEAD_COMPASS_SLIP
PLACE_EDGE = re.compile(r'^[^0-9A-Za-z]+|[^0-9A-Za-z]+$', ASCII)

# How many places one card can name. A pickup and a dropoff on a ride card, a
# merchant and a customer on a delivery one, and a little room for a stacked
# order. Defined here because the accumulator and the journal both cap their own
# collections at the same number and three copies of it is three chances to
# disagree about what a card can hold.
MAX_PLACES = 4

# The longest thing that may be stored as one place. Named because two rules
# consult it now: `keep` refuses anything over it, and the junction seam below
# only looks for a seam in a piece that is over it. A number in two places is
# two chances to disagree about what a card can hold.
MAX_PLACE = 60

# The commonest delivery card puts BOTH ends of the job after one total leg:
#
#     27 min (7.3 mi) total  Rick's Hotwings (Tellmoor)  Holby Place Dr NW &
#     Marlestock Pl NW, Ivyhame
#
# There is no "Pickup" label to anchor on and only one leg, so the leg-tail rule
# picked the whole thing up as a single place — 71 characters of merchant and
# address together, which the 60-character cap then threw away entire. Both ends
# of the job, lost to a length check, on 53 of one shift's 210 cards.
#
# The card's own grammar separates them: Uber prints the merchant with its
# branch in brackets, and where the job goes after that. So the closing bracket
# is the seam.
# 40 rather than 34, measured. `Wendy's (3442 Osbert W. Tallett Parkway N.W.)`
# is 35 inside the brackets and `Olive Garden (Osbert W Tallett Pkwy NW &
# Wilbert Ct)` is 37, and on the driver's own 272-card export those two were
# the only cards the limit touched: both stored NOTHING — no merchant and no
# destination — because the seam was one character out of reach and the whole
# piece then failed the length check below. Widening it moves exactly those two
# and nothing else.
PLACE_MERCHANT = re.compile(r'^(.{2,44}?\([^)]{2,40}\))\s*(.{4,})$', ASCII)

# The other seam, for the cards that write no brackets.
#
# Uber's second layout puts the merchant and the destination on one line with
# nothing but a map-pin icon between them, and the camera turns that icon into
# whatever it likes — `7`, `9`, `©`, or nothing at all. There is no character
# to split on. What there IS, on 13 of the 15 cards this went wrong on, is a
# JUNCTION: the destination is `<street> & <street>` and the merchant is not.
#
# So the seam is the start of the junction, and the merchant is what comes
# before it — when there is EXACTLY ONE. See where this is used: a piece
# holding two junctions is one the reader cannot split, and it stores neither
# half rather than guess which ampersand is the seam.
#
# This paragraph said "the LAST junction on the piece, not the first", which
# was true of a draft and never of the code beside it. An editor making the
# code match the comment would write `at = seams[-1].start()` and reintroduce
# the exact failure the use-site refuses: half a merchant welded to a good
# address and stored as where the job ENDED.
#
# Capitalised words only, and at most four each side, so this anchors on a
# street name rather than on the first ampersand in a line of icon-row sludge.
#
# Not from a capital with another capital before it (`(?<![A-Z])`): a match
# from there is a match from the capital before it too, the same to its right,
# and the leftmost is the one finditer gives, so no seam moves. What it saves is
# a run of capitals with no ampersand after it, which was tried from every
# letter and re-read to its end each time: n²/2, 0.24 s on 4,000 "S"s measured
# here. A run of mixed case ("lIlI…") still costs that; nothing cheaper is
# exact, and only a piece already over MAX_PLACE is asked.
PLACE_WORD_CAP = r"[A-Z][A-Za-z'.]*"
PLACE_JUNCTION_AT = re.compile(
    r'(?<![A-Z])(?:%s\s+){0,3}%s\s*&\s*(?:%s\s+){0,3}%s'
    % (PLACE_WORD_CAP, PLACE_WORD_CAP, PLACE_WORD_CAP, PLACE_WORD_CAP), ASCII)

# ...and an address ends at its town. Nothing on the card marks the end of one,
# which is what left "Lakeview Ter & Windmill Dr, Dorvan ill" in the journal —
# the "ill" is the bottom icon row. A comma, a capitalised name or two, and that
# is the whole address; what follows is furniture.
#
# The possessive is allowed because a card does not always end on a town: "1min
# (0.2 mi) Ruswold Road, Johnny's Hideaway" ends on the venue, and a rule that
# stopped at the first capitalised word after a comma cut it to "Ruswold Road,
# Johnny". Lower case still ends it, which is what keeps the icon row out.
#
# ...and "a capitalised name or two" took its second name from the NEXT LINE.
# normalize() joins the reader's lines with a space, so a capitalised scrap on
# the line under the town reads exactly like the second half of "Gorrel
# Springs". The rig's snap of a Jimmy John's card on 8 October: one frame
# caught the Accept button under the card as `Pverel 8) 4 P`, and the dropoff
# on the panel and in the journal was `Gloamwood Pkwy SE, Solvane Pverel` —
# kept over every frame that read it cleanly, because merge_place keeps the
# longer of two readings of a place.
#
# So the second name is its own group, and find_places asks where the reader
# put it: an address that has reached its town, by PLACE_TOWN, does not take a
# name that begins the next line — right after the town's first name — unless
# that line is itself address-shaped, by looks_like_a_place, the parser's one
# test for that. Measured on the owner's 6,657 frames and stored texts it
# refuses a second name on 97 of them, 53 rows, and every one is furniture or
# the next field: `Uber`, a bag count, `Long trip (45+ min)`, the next leg's
# `Umins (6.5 mi)`, the icon row (`Solvane Pele`, `Dorvan Mbit`, `Harrowen
# Ill`), and once the next merchant, `Tellmoor` / `Little Caesars (1600 …`. Of
# the corpus it refuses only the two cases written for it. Two-word towns DO
# wrap — "Springs" begins a line on 56 of the 137 readings that print
# `, Gorrel Springs`, "County" on 5 of the 22 that print `, Vosk County` and on
# all 7 of `, Garlow County` — and every one is kept, because those are words
# looks_like_a_place already calls a street.
#
# What it still takes is a next line the test calls address-shaped that is not
# the town's: `…, USA` / `Tuckett Way NE & Mavel Pl, Solvane` on row 590,
# `…, Dorvan` / `Five Guys (3450 Vosk Pkwy. NW)` on row 504, `…, Harrowen` /
# `On the way` on row 815, `…, Hollowm` / `SE, Solvane` on row 813 — seven rows
# (466, 504, 590, 757, 813, 815, 943), which read exactly as they did. It is the
# test the rule was asked for, and a tighter one is a different change with a
# replay of its own.
#
# ...and scraps between the comma and the town. The map behind the card ends
# the address's line and begins the town's with icon-row scraps, so the town
# did not follow its comma and the rule above never matched: the whole reading
# was kept, scraps, trailing furniture and all — `Peach Ct NW & Peach Ter NW,
# . Ivyhame`, `Arvan Ct NW & Arvan Xing NW, 7 Tellmoor lstop`. Two readings
# of one address with different scraps are two places to merge_place, and the
# offers page joins places with an arrow: row 423 drew a two-stop route out of
# `…, 28 kt Tellmoor` and `…, ps ? ys ti Tellmoor`. Where the town did not
# follow the comma, the scraps after it come out first — see _town_past_scraps
# — on 321 of the week's readings, 121 rows. Published rows that show one
# address twice go from 15 to 9, and published ends with a scrap before the
# town from 71 to 12.
PLACE_TOWN_NAME = r"[A-Z][A-Za-z]+(?:'s)?"
PLACE_ENDS_AT_TOWN = re.compile(
    r"^(.*?,\s*%s)(\s+(%s))?\b" % (PLACE_TOWN_NAME, PLACE_TOWN_NAME), ASCII)
TOTAL_TAIL = re.compile(r'\btota?l\b', ASCII)

# The leg that is the drive to the pickup, which an Uber card labels "away".
#
# It is inside the total the rate is computed over and it should be: the driver
# spends those minutes and those miles whether or not the job is worth taking.
# It is kept apart because it is the only part of the journey that is not the
# JOB — the gap between where the car happens to be and where the work starts —
# and nothing downstream can separate it again once the legs have been summed.
#
# Deliberately exact, with none of the damage tolerance LEG_TAIL carries for
# "trip". A missed label here records no split at all, which is a silence; a
# loose one would label the wrong leg and hand out a confident wrong distance
# between two jobs. See to_pickup(), which is the rule this feeds.
APPROACH_TAIL = re.compile(r'\baway\b', ASCII)

# What a card calls a leg of the journey. Uber labels every one — "away",
# "trip", "total" — and prints its distance beside its time.
#
# So a minutes-only token that also carries one of these words is a leg whose
# distance did not read, which is the damage legs_short_a_distance exists for.
# One WITHOUT a label is not a leg at all, and the card is full of them:
# "Avg. wait time at pickup 4 min" under the address, a promo chip's "15 min
# left", an ETA badge's "arrives in 9 min". Each became a third leg on a two-leg
# card and tripped the guard, which marked the whole distance untrusted and made
# rate() charge no mileage. On one real shift that was 67 of the 70 three-leg
# cards and a third of every offer read, with the distance complete throughout.
#
# Deciding it on the card's own grammar rather than on a list of phrases that
# are not legs is what makes it hold for the next one: nothing here has to know
# what a promo chip says.
#
# It also fails safe. A real leg that loses BOTH its label and its distance is
# read as not-a-leg, so the other legs' distance is charged instead of none at
# all — a cost that is too low rather than absent, which is the less optimistic
# of the two errors and the only direction that matters here.
LEG_TAIL = re.compile(r'\b(?:away|tr[il1|]p|tota?l|dropoff|drop\s*off)\b',
                      re.IGNORECASE | ASCII)

# The other way a leg says it is part of the journey: it printed a distance and
# the reader did not get it. Matched against the same tail LEG_TAIL sees, on a
# leg that came out with no distance.
#
# LEG_TAIL is a word list, and this driver's ride cards do not use those words.
# They label a leg with an ADDRESS — "12 min (8.1 mi) Oak Ln, Harrowen" — so
# both legs of a two-leg card count as travel only because they carry
# distances. The moment one of them loses its distance it drops out of the set
# legs_short_a_distance counts, the count falls to one, and the rule that exists
# for exactly this damage returns False. Measured: it fires on ONE of the
# driver's 604 cards, and on none of 1080 readings with a leg's distance broken.
#
# A bracket holding a digit is the distance still sitting on the card. It has to
# be the FIRST thing after the minutes, which is the whole difference between
#
#     20 min (7.3 m1) trip                      <- the bracket is this leg's
#     Avg. wait time at pickup: 1 min 9 mins (2.6 mi) Wedgemarsh Rd
#
# where a bracket appears in the wait line's tail too, but another leg's minutes
# come first. Searching the tail loosely instead fires on 43% of clean cards;
# anchored it fires on 3%, and every one of those is an "Add a delivery" card
# whose distance really is printed and really did not read.
#
# This is what a wait line, a promo chip and an ETA badge do not have, which is
# the objection the `travel` set was built to answer: they are followed by the
# next leg, and a leg begins with a word.
#
# Nothing is asked about what is INSIDE the bracket. Requiring a digit there
# sounds like a second belt and is a hole: the number is exactly what the damage
# removes, so "9 min (~ mi)" — the distance gone altogether — carries no digit to
# find. Measured over 3466 readings damaged four different ways, the digit
# clause halved what the rule caught, 2096 down to 1052, and bought nothing: both
# versions fire on zero of the 604 clean cards.
LEG_LOST_MILES = re.compile(r'^[^\w(]{0,3}\(', ASCII)

# What kind of job the card is offering, taken from the words the card prints
# rather than inferred from its numbers.
#
# The offers page used to split "Rides" from "Shop" on whether an item count had
# been read, which is a fact about the OCR and not about the job: 22 offers in
# one real recording ran at shopping speeds with no item count on them, and all
# 22 were filed as rides, so both medians were wrong and neither said so. An
# item count is also not the same question — it buys shopping time, and a shop
# order whose count was missed still shops.
SHOP_CARD = re.compile(r'\bshop\b[\s&+]*(?:and\s*)?\bdeliver', re.IGNORECASE | ASCII)

# No offer averages highway speed door to door once pickup, lights and parking
# are in it. Above this the distance was misread — but see UNREADABLE_MPH: that
# is the line above which a reading is *treated* as unreadable, and it is a good
# deal higher, because the two questions are not the same one.
MAX_MPH = 55.0

# Above this a distance is not merely fast, it is not a distance.
#
# These were one constant, and conflating them cost real money. Losing a decimal
# multiplies apparent speed by exactly ten, so a 6 mph shopping errand comes back
# at 63 mph — which is why MAX_MPH sits at 55, well below it, and why three
# cases in the shared corpus depend on recovery firing at 63.5. But a reading
# that keeps its decimal cannot have lost one, and for those the same 55 was
# being read as "this distance is unusable", which makes rate() drop the mileage
# cost altogether and show gross as net.
#
# The owner's own longest real offer is 115 miles in about two hours: 56 mph,
# genuine, and one mile per hour the wrong side of the line. It was being shown
# at $24.96/hr against a truth of $8.40 — a PASS dressed as a near-miss, on the
# largest commitment on the board. Between 55 and here a distance is at most a
# third out; ten times out is what zeroing the cost was written for.
UNREADABLE_MPH = 75.0


def fix_digits(token):
    return ''.join(DIGIT_FIX.get(c, c) for c in token)


# Digits, one decimal point, an optional sign. Nothing else.
#
# `float()` is far more accommodating than that: it takes '1e3' as 1000, '1_0'
# as 10, 'nan' as a float that compares false against every bound it is later
# checked against, and 'Infinity' as one that clears them all. None of those can
# come off an offer card, and the JavaScript reader has never accepted them —
# `parseFloat` behind this same guard — so a token like `1_0` was a silent
# disagreement between the rig in the car and the phone in the hand.
NUMERIC = re.compile(r'^[+-]?(\d+(\.\d*)?|\.\d+)$', ASCII)


def round2(value):
    """Two decimal places, rounded the way the JavaScript rounds.

    `round()` in Python rounds a half to the nearest *even* digit — 2.675
    becomes 2.67 — while `Math.round` rounds it away from zero, giving 2.68.
    Both are defensible and they are not the same, so the rig in the car and
    the phone in the hand could store a distance that differed in the second
    decimal, and every figure worked out from it would differ too. Nothing a
    card can print reaches that case today, which is exactly the kind of
    agreement that is worth pinning down before something changes and it does.
    """
    return math.floor(value * 100 + 0.5) / 100.0


def to_number(token):
    if token is None:
        return None
    s = fix_digits(str(token)).replace(',', '.').strip()
    if not NUMERIC.match(s):
        return None
    try:
        return float(s)
    except ValueError:
        return None


# Whitespace, as the UNION of what the two languages call it.
#
# Python's `\s` is Unicode and JavaScript's is not, and they disagree about
# exactly six characters: U+001C to U+001F and U+0085 collapse in Python only,
# U+FEFF in JavaScript only. normalize() runs `\s+` in both ports, so a card
# carrying one of those six arrives as two different strings and every rule
# downstream reads a different card.
#
# It reaches a published number, and in both directions. The map screen this
# parser refuses - "$ 22min" among route times - is refused by whichever port
# collapsed the character and taken as a $22 payout by the other: U+0085 makes
# the browser publish it, U+FEFF makes the Pi. Six invisible characters
# deciding whether a road is rated as an offer.
#
# So each port is told about the other's set, and both collapse the union. No
# card on file carries any of the six; this is a hole closed rather than a bug
# repaired, and the corpus now holds all six so it stays closed.
WHITESPACE = re.compile(r'[\s\ufeff]+')


# A RUN OF APOSTROPHES INSIDE A WORD IS ONE (the owner's DoorDash card of
# 22 Dec). The store read "<Name>’'s Tavern" on some frames - the curly mark
# and a straight one after it, the reader seeing the glyph twice - and
# "<Name>’s" on the others. normalize() turned the pair into '' and kept the
# two; find_stores takes the name off the RAW line and kept ’' as read; and
# the panel showed the name with a double quote in it. Three spellings of one
# store across one card's frames, so the frames disagreed on the pickup.
#
# Every mark the reader gives for an apostrophe - the curly pair, the curly
# quotes, the acute accent, the backtick, the straight one - and any run of
# them, between two letters, is one ASCII apostrophe. Only between letters:
# a mark at a word's edge is a quote or the reader's noise ("’ . '" on a card
# of the corpus), and is left as it was. The JavaScript port (oneApostrophe)
# reads the same set the same way.
APOSTROPHES = re.compile(r"(?<=[A-Za-z])['‘’“”´`]+(?=[A-Za-z])")


def one_apostrophe(text):
    """`text` with each run of apostrophe marks between two letters one
    ASCII apostrophe. See APOSTROPHES."""
    return APOSTROPHES.sub("'", text or '')


def normalize(text):
    text = one_apostrophe(str(text or ''))
    text = re.sub(r'[‘’“”]', "'", text)
    text = re.sub(r'[–—−]', '-', text)
    text = text.replace(' ', ' ')
    return WHITESPACE.sub(' ', text).strip()


def line_starts(raw_text):
    """Where the reader began each line after the first, as offsets into
    normalize(raw_text).

    normalize() throws the line breaks away so that every rule can be written
    without caring how the engine broke the lines, and nothing downstream of it
    could ask where they had been. One rule needs to — where an address ends at
    its town, see PLACE_ENDS_AT_TOWN — so this says where they fall, in the
    flattened text that rule reads.

    By construction rather than by arithmetic: each line normalized on its
    own, the empty ones dropped, joined with the one space normalize() would
    have put there. That is normalize(raw_text) exactly — a line break is
    whitespace, so normalize() makes one space of it and of the whitespace on
    either side, and what it does to the rest of a line it does to that line
    alone — so the offsets cannot drift from the text they index.
    rpi/test_parser.py and tests/parser.test.js hold each port to that over
    every text in the shared corpus.
    """
    starts, at = [], None
    for line in re.split(r'[\r\n]+', str(raw_text or '')):
        part = normalize(line)
        if not part:
            continue
        if at is None:
            at = len(part)
        else:
            starts.append(at + 1)
            at += 1 + len(part)
    return starts


# A number that is a duration or a distance, wearing a dollar sign.
#
# The rig photographs whatever is on the phone, and between jobs that is the map.
# One screen off this driver's own shift:
#
#     The Townes at Morvaine ... Windsor Drive ... 3min  11 min  $ 22min
#     3 min (1.0 mi)  Fastest route now due to traffic conditions
#
# Route alternatives, with a map glyph in front of one of them that read as a
# dollar sign. find_pay took $22, the four times added to 39 minutes, and the
# panel showed a green **ACCEPT at $33.38/hr** for a road. It went into the
# journal as an offer and into the medians as a rate.
#
# The grammar is the card's own and needs no list of screens: a payout says what
# it is, or says nothing, but it is never glued to a unit. "$13.05 ... $ 12 min
# (6.3 mi)" is a real card off the same shift, where a stray glyph sits in front
# of the leg — the $12 is refused and the $13.05 headline is untouched, which is
# the whole test of whether this rule is narrow enough.
#
# One card in 604 changes: the map stops being an offer and becomes an
# unfinished reading, which is what it is. No corpus text moves.
#
# Only the abbreviations these screens actually print — "min", "mins", "mi" —
# and not the spelled-out forms LEG tolerates. A merchant is what sits next to a
# payout when the label between them does not read, and "$12 Minute Maid Park"
# would lose its payout to a rule that accepts "minute". Narrowing to the
# printed grammar is the same move LEG_TAIL makes, and it costs nothing: no card
# in 604 is read differently either way. "Mi Casa" is the collision that
# remains, and it is the safe direction — no payout, so no verdict, rather than
# the wrong one.
PAY_IS_A_DURATION = re.compile(
    r'\$\s*(?:' + DC + r'{1,4}(?:[.,]' + DC + r'{1,2})?)\s*'
    r'(?:m[il1|]ns?|mi)\b',
    re.IGNORECASE | ASCII)

# ...and a number that is a bonus on every order, wearing a dollar sign.
#
# The app asks the driver to change zones with a prompt of its own, and five of
# them on the owner's week were journalled as offers. Row 565 in full:
#
#     GA: Harrowen North / Switch to this zone / with peak pay! /
#     +$1.00/order until 8:20 PM / Avg. offer wait / 1min / Don't switch
#
# find_pay took the bonus as the payout and the zone's average wait as the job's
# duration: $1 over 5 minutes, $12.00/hr PASS (row 71); $1 over 3, $20.00/hr
# PASS (rows 74 and 100); $1 over 1, withheld as `time` (row 565); $2 over 11,
# $10.91/hr PASS (row 806). A verdict and a rate on the panel for a screen that
# offers no job, and five offers in the day's count that were never offered.
#
# Refused by the same grammar as the duration above: a payout is never glued to
# a unit, and "/order" is a unit. It is the only money on every one of the
# prompt's 29 frames on file — the 24 kept scans and the 5 stored texts — so
# refusing it leaves no payout, and the prompt reads as what it is: a screen
# with no offer on it, the same as a navigation screen. "/order" appears on no
# other frame of the week's 5,491 or text of its 1,166, and in none of the 340
# texts the shared corpus held before the prompt's own five were added.
#
# The FIGURE is refused, not the screen. The headline ("Switch to this zone")
# and the button ("Don't switch") also read on all 29 frames, and anchoring on
# either would refuse every payout in a crop that held a card beside the prompt.
# This can only ever take away a number that was not a payout. Fourteen real
# offers in the week carry a "Busy + Peak Pay" banner; it prints no amount and
# no "/order", so none of them moves — they are offers, and the corpus holds
# seven of them to it.
#
# `parse()` reports `promo` off the same pattern, so the loop can file the
# prompt as a prompt rather than as the screen after a card. See note_promo in
# journal.py.
PAY_IS_PER_ORDER = re.compile(
    r'\$\s*(?:' + DC + r'{1,4}(?:[.,]' + DC + r'{1,2})?)\s*/\s*order\b',
    re.IGNORECASE | ASCII)


def find_pay(text, where=None, printed=None, figures=None, labelled=None,
             pointed=None):
    """The offer's headline payout, and — if asked — where every headline was.

    `figures`, when given a list, is filled with the position of EVERY figure
    that could have been the payout — headline-printed or not, one per `$`
    (the "$1" fragment PAY_SPLIT joins and the join start at the same one).
    Asked by pipeline.py of a crop it found, which must hold one card's
    payout and no other. See payout_figures.

    `labelled`, when given a list, has one flag appended: whether the payout
    chosen stands directly before the card's headline label or the rider's
    star (HEADLINE_AFTER) — the figure the card itself calls its pay. Asked by
    parse() for `payLabelled`, which is what lets a later read of the same card
    correct the first (journal.OfferLog.consider) and what says two reads that
    disagree are a doubt rather than a choice (scan_pi.pay_disagrees).

    `pointed`, when given a list, has one flag appended: whether the payout
    chosen was READ with its decimal point and both cents in its own figure
    ("$7.10", never a join of two pieces), parse()'s `payPoint`. The
    accumulator asks it of two reads of one card that disagree by a factor of
    a hundred: see accumulate.point_lost.

    `printed`, when given a list, has one flag appended: whether the payout
    chosen is printed the way a card prints its headline — to the cent, or
    followed at once by its label or the rider's star (CENTS, HEADLINE_LABEL).
    The same test `where` applies to the figures that are NOT chosen, asked
    here of the one that is. See pay_is_printed.

    `where` is filled with (amount, position) for the chosen payout and every
    other figure that looks like a headline, in the order they appear. parse()
    needs that to know where one card stops: Uber's Trip Radar screen lists
    offers, so the top of the NEXT card shows below the first, and the only
    thing marking the boundary is where the next headline starts. Gathered HERE
    rather than re-derived by the caller so there is one rule for what counts as
    a headline rather than two that can drift apart.

    "Every figure that passed this filter" is what it used to hold, and a figure
    passing this filter is only a figure that could be the payout — the largest
    one wins, so a stray `$3` off the map layer never mattered to `best`. It
    mattered to the boundary. On the owner's week, 71 figures other than the
    chosen payout, at positions of their own, armed a second-card boundary on
    47 rows of 1,166, and 69 of them printed no cents: `$3`, `$4`, `$5` glyphs
    in the map sludge. The `$1` fragment PAY_SPLIT's join is built from armed
    it too, from the join's own position, on 30 frames. Where one sat inside a
    card it cut the card short. Row 505's `$5`, 15
    characters after `$11.47`, blanked the card from there on, so the frame
    gave no minutes, no miles and no places — the Kroger disappeared with
    nothing saying so. Row 2's `$ 3`, between the $26.04 card's two legs, left
    only the 8-minute approach, and the panel read $188.10/hr for the first
    two reads of that offer. The 2 that printed cents are row 410's `$6.53`,
    the one real second card of the week, and they still bound it. A figure
    without cents still counts when the card's label or the rider's star
    follows it at once, because whole-dollar offers are printed that way. See
    CENTS and HEADLINE_LABEL.
    """
    chips = [m.span() for m in PAY_CHIP.finditer(text)]
    chips += [m.span() for m in PAY_PART.finditer(text)]
    found = []
    units = [m.span() for m in PAY_IS_A_DURATION.finditer(text)]
    units += [m.span() for m in PAY_IS_PER_ORDER.finditer(text)]

    def in_chip(m):
        # A figure inside a "+$0.50 included" chip is part of the payout, not a
        # candidate to be it. See PAY_CHIP: without this the largest-figure rule
        # hands a green light to a chip whose decimal point did not read. The
        # same for "Includes $3.00 tip", "+$2.00 promo" and the rest: PAY_PART.
        return any(start <= m.start() and m.end() <= end for start, end in chips)

    matches = list(MONEY_STRICT.finditer(text)) or list(MONEY_LOOSE.finditer(text))
    # Each headline label outside a chip, as (where it ends, where the journey
    # under it starts): the stretch in which a figure is a part of the pay.
    # See HEADLINE_WORD. One pass for the journey and a bisect per label, so a
    # text of nothing but labels is not a search per label to its end.
    journey = [m.start() for m in HEADLINE_ZONE_END.finditer(text)]
    labels = []
    for lab in HEADLINE_WORD.finditer(text):
        if in_chip(lab):
            continue
        k = bisect.bisect_left(journey, lab.end())
        labels.append((lab.end(), journey[k] if k < len(journey) else len(text)))
    # Which of `found` stand directly before a label, by index.
    anchored = set()
    best = None
    # Which of `found` are figures whose cents did not read, by index: the
    # joins below start at the same `$` as the figure they mend. See CENTS_LOST.
    lost = set()
    # ...and which read their point and cents in the figure itself. See
    # `pointed` above.
    point = set()
    for m in matches:
        if in_chip(m):
            continue
        # An amount has to contain a real digit. `DC` lets a letter stand in for
        # a digit inside a number that is otherwise confirmed, which is right —
        # but a token made ENTIRELY of those stand-ins is not a number that lost
        # a character, it is a word.
        #
        # "$ Bound Ct & Shoals" came off a real card. B reads as 8, o reads as
        # 0, and a street name two lines below the headline became an EIGHTY
        # DOLLAR payout on a $9.03 delivery — published at $153.52/hr, the
        # highest ACCEPT of that shift. The dollar sign was real; every digit
        # after it was a guess.
        #
        # This is the rule find_legs already applies to a duration, in the same
        # words: "the number in front of it has to contain a real digit; 'SI
        # min' is two guesses stacked, and stacked guesses are how noise becomes
        # data." Money never got it. Two cards in 604 change, both from a
        # phantom $80 to their true $9.03, and no corpus text moves.
        # ...and a figure that is really a duration or a distance is not a
        # candidate either, nor a bonus per order. See PAY_IS_A_DURATION and
        # PAY_IS_PER_ORDER.
        if any(start <= m.start() and m.end() <= end for start, end in units):
            continue
        if not HAS_DIGIT.search(m.group(1)):
            continue
        v = to_number(m.group(1).strip())
        # The offer headline is the largest dollar figure; promo lines are smaller.
        if v is not None and 0 < v < 2000:
            found.append((v, m.start(),
                          bool(CENTS.search(m.group(1))
                               or HEADLINE_LABEL.match(text, m.end()))))
            if HEADLINE_AFTER.match(text, m.end()):
                anchored.add(len(found) - 1)
            # ...whose cents the reader lost, if it printed none of its own and
            # the point or a mark where the point goes follows it. See
            # CENTS_LOST: it competes, and if it wins there is no payout.
            if not re.search(r'[.,]', m.group(1)) and CENTS_LOST.match(text, m.end()):
                lost.add(len(found) - 1)
            if CENTS.search(m.group(1)):
                point.add(len(found) - 1)
            if best is None or v > best:
                best = v

    # A headline the reader cut in half. See PAY_SPLIT: the halves are put back
    # together only where the card's own label follows them, and the joined
    # figure then competes as an ordinary candidate. It always beats the "$1"
    # fragment it was built from — joining digits can only make a number larger
    # — so the largest-figure rule picks it up without any special standing.
    for m in PAY_SPLIT.finditer(text):
        if in_chip(m):
            continue
        # ...nor a join whose first half is a chip's own figure. in_chip asks
        # for the WHOLE match inside a chip, and a join runs past the chip
        # into the headline: "Peak Pay +$1 12.50 Guaranteed" matched PAY_PART
        # on "Peak Pay +$1", and the split took that $1 and the $12.50 after
        # it for $112.50, green at $110/hr over an hour (invented, both
        # ports). A figure that is part of the pay is never half of the pay.
        # A lone `$1` with no chip around it ("$1 11.47 Guaranteed") is still
        # joined: a headline genuinely cut there reads the same, and refusing
        # every join over $100 would undercount that card instead.
        if any(start <= m.start(1) < end for start, end in chips):
            continue
        # Both halves, because joining two guessed halves is the same two
        # guesses stacked with an extra step in between.
        if not (HAS_DIGIT.search(m.group(1)) and HAS_DIGIT.search(m.group(2))):
            continue
        v = to_number(m.group(1).strip() + m.group(2).strip())
        if v is not None and 0 < v < 2000:
            found.append((v, m.start(), v < JOIN_UNSURE_AT))
            anchored.add(len(found) - 1)
            if best is None or v > best:
                best = v
    # The cents cut off by a space. See PAY_CENTS_SPLIT. The joined figure only
    # ever exceeds its own dollars by under a dollar, so it beats them and no
    # other figure it would not have lost to anyway.
    for m in PAY_CENTS_SPLIT.finditer(text):
        if in_chip(m) or not HAS_DIGIT.search(m.group(1)):
            continue
        if any(start <= m.start() and m.end() <= end for start, end in units):
            continue
        v = to_number(m.group(1) + '.' + m.group(2) + m.group(3))
        if v is not None and 0 < v < 2000:
            found.append((v, m.start(), True))
            if best is None or v > best:
                best = v
    # The card printed its headline label: a figure under it, before the
    # journey, with no label of its own is a part of the pay, never the pay.
    # A later label's stretch ends no earlier than an earlier one's, so the
    # last label at or before a figure is the one to ask. See HEADLINE_WORD.
    anchored_at = set(found[i][1] for i in anchored)
    # Every figure, refused below or not: `figures` asks how many cards a found
    # crop holds, and counting one more only ever refuses a rescue. The stacked
    # card's "$22.75 / Guaranteed (incl. tips) / 3.2 imi / Decline / $9 . 40"
    # has its distance misread, so the stretch under the upper card's label
    # runs on to the lower card's "$9" — which is the lower card's payout and
    # a second card (rpi/test_pipeline.py, rescue_refused).
    if figures is not None:
        figures.extend(sorted(set(at for _, at, _ in found)))
    if labels and found:
        starts = [lo for lo, _ in labels]

        def after_a_label(at):
            k = bisect.bisect_right(starts, at) - 1
            return k >= 0 and at < labels[k][1]
        keep = [i for i, one in enumerate(found)
                if i in anchored or not after_a_label(one[1])]
        # ...and gone from the lists below, not only from the choice: such a
        # figure is no headline, so it must not start a second card in
        # `where` (one_card) or be the `printed` answer (it still counts in
        # `figures`, above). Before c05858f the boost's "$1.68", printed to the cent,
        # was that second card's headline: one_card gave the read's legs to
        # it, the $9.09 above had no journey and never locked, and only the
        # reads with the boost alone reached the journal.
        lost = set(n for n, i in enumerate(keep) if i in lost)
        point = set(n for n, i in enumerate(keep) if i in point)
        found = [found[i] for i in keep]
        best = max((one[0] for one in found), default=None)
    # The largest figure is one whose cents the reader lost, and nothing of the
    # same value read whole: no payout at all, not the next figure down. See
    # CENTS_LOST.
    if best is not None and all(i in lost for i, one in enumerate(found) if one[0] == best):
        best = None
    if labelled is not None and best is not None:
        labelled.append(any(one[0] == best and one[1] in anchored_at for one in found))
    if pointed is not None and best is not None:
        pointed.append(any(one[0] == best and i in point for i, one in enumerate(found)))
    if printed is not None and best is not None:
        printed.append(min((one for one in found if one[0] == best),
                           key=lambda one: one[1])[2])
    if where is not None:
        # The chosen payout is kept whatever it printed, and it is the FIRST of
        # its value by position — the one one_card and card_span take as `top`.
        # By index rather than by position, because the `$1` fragment and the
        # join built from it start at the same `$`.
        found.sort(key=lambda one: one[1])
        chosen = next((i for i, one in enumerate(found) if one[0] == best), None)
        where.extend((v, at) for i, (v, at, headline) in enumerate(found)
                     if headline or i == chosen)
    return best


def pay_is_printed(text):
    """Is the payout in this text printed the way an offer card prints one?

    To the cent, or a whole dollar followed at once by the card's own label or
    the rider's star: Uber prints "$7 Guaranteed", "$10 Includes expected tip",
    "$18 * 5.00"; DoorDash "$14 incl. tips" (HEADLINE_LABEL). Asked by
    pipeline.py of a reading taken through a crop it FOUND rather than one the
    driver drew (see Scanner._look): a found card printing "$14." read as
    $14.00, a whole reading and a confident wrong figure
    (pipeline.rescue_refused says where that was seen). The drawn box's own
    reads are not refused for it — that would refuse every whole-dollar card
    read with something between the figure and its label, which is 144 of the
    week's 208 (see CENTS) — only held off the panel until a second frame
    agrees (scan_pi.unsure_payout). The JavaScript twin is payIsPrinted, and
    cases.json's `printed` section holds the two to one answer.
    """
    flag = []
    return find_pay(normalize(text or ''), printed=flag) is not None and bool(flag and flag[0])


def payout_figures(text):
    """How many figures in this text could each have been an offer's payout.

    Every dollar figure find_pay would weigh — not inside a "+$0.50 included"
    chip or a "+$2.00 promo" / "Includes $3.00 tip" (PAY_PART), not a duration, a distance or a bonus per order, with a real digit
    in it — counted once per `$`, whether or not it is printed as a headline.
    Asked by pipeline.py of a reading taken through a crop it FOUND, and of
    nothing else: a found crop is one card, and a second figure in it means
    the walk up from the button ran through another card above it. The drawn
    box is not held to this — a Trip Radar list and a stray map `$3` are
    one_card's business there (see find_pay's `where`).
    """
    at = []
    find_pay(normalize(text or ''), figures=at)
    return len(at)


def find_legs(text):
    legs = []
    for m in LEG.finditer(text):
        # A whole hour with no minutes printed (HOUR_ONLY): kept only with its
        # hours and the distance in its bracket. The hour's own digit and
        # number are asked just below, as they are of every leg.
        if m.group(3) is None:
            if m.group(2) is None or m.group(4) is None:
                continue
            mins = 0
        else:
            mins = to_number(m.group(3))
            if mins is None:
                continue
            if not HAS_DIGIT.search(m.group(3)) \
                    and not hour_vouches_for_minutes(m.group(2), mins):
                continue
        # An hour unit whose number has no real digit — "l hr" — is a leg
        # that did not read, not a leg with no hours; matched, it dropped
        # sixty minutes and called a ten-minute job whole.
        if m.group(2) is not None and not HAS_DIGIT.search(m.group(2)):
            continue
        # ...and an hour that has a real digit and still is not a number:
        # `1Lhr 29 min`. LEG is compiled IGNORECASE, so DC's `l` also matches
        # an `L` that DIGIT_FIX does not map (nor a `q`), the guard above sees
        # the 1 and passes, to_number gives None, and `or 0` below made it no
        # hours at all. 12 Oct: a $31.28 card, `1hr 29 min (34.6 mi) total`,
        # was journalled `go` at 29 minutes off its last frame's `1Lhr 29 min`
        # where the window's earlier rows had it at 89, `no`. Refused here like
        # the digitless hour: the hour is printed, it did not read, and the
        # next frame supplies it. Not read as a 1: an L is not in DIGIT_FIX and
        # this is not the place to add a guess to it.
        if m.group(2) is not None and to_number(m.group(2)) is None:
            continue
        # ...and the same leg again, when the hour's number did not read as a
        # number AT ALL. `Thr 21min` is `1hr 21min` with the 1 read as a T, and
        # T is deliberately not in DC — "too risky to match on", which is the
        # right call, because a T that really is a T must not become a 1. So
        # the hours group cannot match, the scan starts at the minutes instead,
        # and the guard above never runs: it is gated on that group HAVING
        # matched. Sixty minutes vanish from a leg that then looks perfectly
        # clean — no label, no total, one leg — so is_whole calls the reading
        # finished and doubt() sees an ordinary pay over ordinary minutes.
        #
        # This is the same fault the corpus case above says is closed, coming
        # back through the half of the character space that guard cannot see.
        #
        # 21 frames of the owner's 5,491 state an hour this way, all of them
        # glued (`Thr`, `thr`, `1Thr`). On 9 of the 12 rows consensus across
        # frames repairs it; on 3 the damaged frames are the majority and all
        # three reached the journal as `go` at 4-6x the real rate. 0 of the
        # corpus's 314 texts have the shape at all, glued or spaced.
        if m.group(2) is None and HOUR_UNREAD.search(text[:m.start()]):
            continue
        minutes = (to_number(m.group(2)) or 0) * 60 + mins
        if minutes <= 0 or minutes > 600:
            continue

        # The distance printed BEFORE the time, if the card put it there. It
        # keeps the two rules a lone distance already keeps: a real digit, and
        # not preceded by a digit or a decimal point — without the second,
        # "1.9 mi" damaged to ".9 mi" reads as nine miles.
        lead = m.group(1)
        start = m.start()
        if lead is not None and (
                not HAS_DIGIT.search(lead)
                or (m.start(1) > 0 and text[m.start(1) - 1] in '0123456789.,')):
            lead = None
        # DoorDash's "3 stops (7.8 mi) · 30 min": the bracketed distance before
        # the time. See STOPS_LEAD. The leg starts at the bracket, so the
        # distance sits inside it and is not also an orphan.
        if m.group(1) is None:
            s = STOPS_LEAD.search(text, max(0, m.start() - 40), m.start())
            if s and HAS_DIGIT.search(s.group(1)):
                lead, start = s.group(1), text.rfind('(', 0, s.start(1))
        # The bracketed one wins when a card prints both: the bracket is the
        # card saying which time this distance belongs to.
        side = m.group(4) if m.group(4) is not None else lead
        miles = to_number(side)
        # NOT the real-digit rule that money and the lone distance now keep,
        # and the reason is worth writing down so it is not "fixed" later.
        #
        # Refusing "(SO mi)" leaves the leg with a time and no distance, and on
        # a single leg the card labelled `total` that reading calls itself
        # WHOLE: no distance means no mileage charged, so `$12.45 20 min (SO
        # mi) total` goes from $32.85/hr with a distance to $37.35/hr without
        # one, unflagged, and into the medians. Today the same token becomes
        # 50 miles, which check_distance catches as 150 mph and pulls back.
        #
        # A guard that turns a caught error into a silent one is not a guard.
        # The honest fix is for a leg that lost its distance to stop the
        # reading being whole — which legs_short_a_distance already does for
        # two legs and cannot do for one — and that belongs with that work,
        # not here.
        if miles is not None and (miles < 0 or miles > 500):
            miles = None
        # A decimal point is a pixel or two through a lens and is the first
        # thing to be lost, so remember whether this reading actually had one.
        had_decimal = side is not None and bool(re.search(r'[.,]', side))

        # Recover a decimal lost from this leg alone, before it reaches the sum.
        # "20 min (7.3 mi)" read as "(73 mi)" is a 219 mph leg, and left alone it
        # does more than inflate the distance: a merger keying legs by distance
        # files it as a *third* leg beside the real one, so a 23-minute card
        # reports 43 minutes. Checking each leg against its own time catches it
        # while it is still identifiable as the leg it came from.
        miles, leg_corrected = recover_decimal(minutes, miles, had_decimal)
        # A bracketed distance with a leading zero and no point is a point the
        # reader lost: no card prints "(09 mi)". "(+ 0.9 mi)" read once as
        # "( 09 mi)" on the 12 Oct shift; 9 miles in 11 minutes is 49 mph, under
        # MAX_MPH, so recover_decimal let it stand and the offer was journalled
        # at 9.0 miles. Not put back as 0.9 — the leg is left without its
        # distance, which `lostMiles` and legs_short_a_distance already make
        # uncertain and not whole, and another frame supplies the real one.
        # Only inside a bracket the reader saw: an unopened "027 mi)" is the
        # bracket itself read as a 0, and is not this. Measured over the 23,693
        # texts on file: 30 texts, every one a total leg, `( 09 mi)` included;
        # the "4 min (06 mi)" approach legs recover_decimal already fixes are
        # left to it.
        if (not leg_corrected and miles is not None and m.group(4) is not None
                and text[:m.start(4)].rstrip().endswith('(')
                and re.match(r'[0Oo]\d', side) and not had_decimal):
            miles = None
        # ...and the same lost point UNDER the speed line, where nothing above
        # can see it. recover_decimal and check_distance act only past MAX_MPH,
        # so a ten-times distance at a believable speed stayed a trusted one:
        # `50 min (45 mi) total` for a 4.5 mile job is 54 mph, charged 45 miles
        # at $0.35, -$5.46/hr and PASS where the card is $11.55/hr. The card's
        # own printing is the signal. Uber prints the distance after its time
        # to one decimal place, `(8.0 mi)`, so one of 10 or more with no point
        # is suspect. Over the corpus's strings 432 such distances carry a
        # point and 30 do not, 23 of those 10 mi or more, and nearly all are
        # visibly lost points that only the speed line was catching:
        # `(69 mi)` on 25 min, `(76 mi)` on 23. Flagged, not corrected: the
        # distance stays what was read and the reading's milesUncertain says
        # so, which charges no mileage and caps the verdict at CLOSE CALL
        # (rate()'s uncosted rule) until a frame of the card reads the point.
        # Not DoorDash's `8.3 mi + 36 min`, whose distance comes before its
        # time and is left as it was.
        point_lost = bool(miles is not None and miles >= 10 and not had_decimal
                          and not leg_corrected and m.group(4) is not None)

        tail = text[m.end():m.end() + 14].lower()
        legs.append({
            'minutes': minutes, 'miles': miles, 'hadDecimal': had_decimal or leg_corrected,
            'isTotal': bool(TOTAL_TAIL.search(tail)), 'corrected': leg_corrected,
            # Whether the card called this leg the drive to the pickup. See
            # APPROACH_TAIL and to_pickup().
            'isApproach': bool(APPROACH_TAIL.search(tail)),
            # Whether the card labelled this as part of the journey. Only
            # consulted for a leg with no distance, where it is the difference
            # between a leg that lost its miles and a line that never had any.
            'labelled': bool(LEG_TAIL.search(tail)),
            # The same question asked of the card's punctuation rather than its
            # vocabulary: a bracket sitting where this leg's distance should be,
            # on a leg that has none. See LEG_LOST_MILES. Only meaningful when
            # the distance did not read, so it is not set when one did — a leg
            # that has its miles is already part of the journey.
            # ...or the leg's own distance group matched and the token inside
            # it would not become a number.
            #
            # The tail test can only ever see a bracket the LEG regex FAILED to
            # consume, so it catches damage that lands on the unit - "(8.1 m1)"
            # - and is blind to damage that lands on the digits, which is the
            # class this rule was written for. "(8.L mi)" is a "1" read as an
            # "L", which this file calls the commonest single confusion there
            # is: DC accepts the L, the bracket is swallowed by the match, the
            # tail begins at the address, and the leg dropped silently out of
            # the journey. Measured on a two-leg card: 17 minutes charged
            # against 1.8 of the journey's 9.9 miles, whole and unflagged, a
            # green $72.49/hr where the truth is $63.92.
            #
            # `side` is what the card printed in the distance slot. Non-empty
            # with no number out of it is the same statement the bracket makes,
            # read from the other side.
            'lostMiles': miles is None and (side is not None
                                            or bool(LEG_LOST_MILES.search(tail))),
            # Whether the distance was printed AFTER the time — `14 min (3.7
            # mi)`, the Uber layout — rather than before it, `8.3 mi + 36 min`,
            # DoorDash's one-line summary of a whole job. See half_a_ride.
            'milesAfter': m.group(4) is not None,
            # A distance after its time, 10 mi or more, with no point read.
            # See point_lost above and distance_point_lost.
            'pointLost': point_lost,
            # Where this leg sat in the text, so the address printed after it
            # can be found without searching the whole card again.
            'start': start, 'end': m.end(),
        })
    return legs


def recover_decimal(minutes, miles, had_decimal):
    """Put back a decimal point this leg clearly lost. Returns (miles, corrected).

    Deliberately narrower than check_distance: it only ever divides by ten, only
    when the reading had no decimal at all, and only when doing so lands the leg
    back in a believable range. Anything else is left for the total to judge,
    because leg times are whole minutes and a two-minute leg is too coarse to
    argue with — a rounded 2 min over 2.0 mi is already "60 mph" and perfectly
    real.
    """
    if miles is None or not minutes or had_decimal:
        return miles, False
    if miles / (minutes / 60.0) <= MAX_MPH:
        return miles, False
    recovered = miles / 10.0
    if recovered / (minutes / 60.0) <= MAX_MPH:
        return recovered, True
    return miles, False


def to_pickup(legs):
    """The leg that is the drive to the pickup, when the card split it out.

    The journal has always stored a card's TOTAL distance and time, which
    includes getting to the pickup. That is the right figure to judge an offer
    on — the driver spends it either way — and it is the wrong figure for every
    question about where the WORK is, because it moves with wherever the car
    happened to be when the card arrived.

    Two jobs at once is the question that needs the difference. How far the
    second pickup sits from the first dropoff cannot be recovered from a total
    that has an unknown approach folded into it, and the card states the split
    perfectly plainly. It was being read and thrown away.

    Refuses in four cases rather than guessing, because every one of them
    would produce a wrong distance rather than no distance:

      - fewer than two legs. A lone "away" leg is a card that has not finished
        arriving; reporting it would let a caller work out a trip of zero.
      - no leg the card named as the approach, which is most delivery cards:
        they state one "total" and never say how much of it is the drive to
        the restaurant. The card may name it with the word "away" or by where
        it printed the pickup - see laid_out_approach, which sets the same
        flag off the layout so this rule stays the only one that decides.
      - more than one leg claiming to be the approach, which is damage.
      - a leg whose own speed is impossible. The three above are about the
        SHAPE of the card; this one is about the numbers on the leg the shape
        picked out, and nothing else asks. check_distance runs on the summed
        card, where one absurd leg can hide inside a believable total.

    Returns the leg, or None. The caller subtracts.
    """
    if not legs or len(legs) < 2:
        return None
    approach = [leg for leg in legs
                if leg.get('isApproach') and not leg.get('isTotal')]
    if len(approach) != 1:
        return None
    leg = approach[0]
    # The fourth refusal, and the only one about the NUMBERS rather than the
    # shape. Row 18 of the owner's week is what it is for: one frame of eight
    # read `1 min (46.0 mi)` where the other seven saw no approach leg at all,
    # and the merge keeps it, because isApproach is ORed across a window so
    # that a glare frame cannot lose a leg the card really printed. A leg no
    # other frame saw then published `toPickupMiles: 46.0` on a job whose whole
    # trip is 10.6 miles.
    #
    # UNREADABLE_MPH and not MAX_MPH, and the corpus already says why: "a
    # plausible short leg is left alone, however fast it rounds to" is 2 min
    # over 2.0 mi - 60 mph, and real, because leg times are whole minutes and
    # too coarse to argue with. Above 75 there is nothing left to defend.
    # recover_decimal has already had its turn at parse time and only ever
    # divides by ten; 46.0 mi had its decimal and was never a candidate.
    #
    # Measured before it was written: 0 of the corpus's 32 approach cards and
    # 1 of the real week's 102 move. It is sited here rather than beside
    # check_distance because this is the one rule that decides - a guard in
    # laid_out_approach would leave the word-labelled cards unguarded and
    # answer the same question in a second place.
    if leg.get('minutes') and leg.get('miles') is not None:
        if leg['miles'] / (leg['minutes'] / 60.0) > UNREADABLE_MPH:
            return None
    return leg


def two_leg_layout(legs):
    """Whether the card printed the shape `leg, place, leg, place`.

    Written once and asked by both the rules that read that shape —
    laid_out_approach, which takes the drive to the pickup off it, and
    place_ends, which takes which end each place is. Two copies of this
    question is the third fault class, and they would drift: the same card has
    to give the same answer to "is this the layout" whichever rule is asking.

    The clauses and what each costs are argued at laid_out_approach, which is
    where they were measured. In short: anything but two legs cannot be this
    shape, and a leg the card called a `total` is the whole journey in one line
    and cannot be half of it — which is also what a frame holding two delivery
    cards looks like. leg_travels refuses the pickup-wait line, `Avg. wait time
    at pickup: 3 min`, which the card prints in exactly the slot the first leg
    occupies.

    BOTH leg_travels calls are live here, and one of them looked dead an hour
    before this function existed. laid_out_approach adds a stronger guard of
    its own — the leg it publishes must STATE a distance — which subsumes
    leg_travels for the FIRST leg, so while that was the only caller the first
    call could not change an answer and was deleted as a branch no input could
    reach. place_ends publishes no number and has no such guard, so for it that
    call is the only thing between a wait line and being read as where the job
    starts. A branch is dead only with respect to its callers, and this one
    grew a second one.

    The distance guard is NOT here, deliberately. It belongs to
    laid_out_approach alone, because that rule publishes a number off the leg
    and this one only reads an order.
    """
    if legs is None or len(legs) != 2:
        return False
    if legs[0].get('isTotal') or legs[1].get('isTotal'):
        return False
    return bool(leg_travels(legs[0]) and leg_travels(legs[1]))


def place_ends(legs, places, whose):
    """Which end of the job each place is, as the card's own ORDER states it.

    Returns a list beside `places`: 0 where the card put the name against the
    FIRST leg, which is where the job starts; 1 against the second, which is
    where it ends; None where the card did not say. All None unless the layout
    is the one two_leg_layout reads.

    This exists because the two ends were being decided by the ORDER OF THE
    LIST and the list is not in journey order. `places` reaching find_pickup is
    a union across every frame of the window, appended in the order the frames
    arrived, and find_pickup takes the first entry while find_dropoff takes the
    last. Measured by replaying the accumulator over the owner's own week —
    1,166 offers, 5,491 frames — that gave the wrong label on 9 of them, in
    three shapes:

      - the two ends SWAPPED (rows 18, 113, 659). A frame that read only the
        destination arrived first, so the destination became places[0].
      - the destination recorded as a second reading of the PICKUP (rows 213,
        811, 812), because two readings of one street that _same_place cannot
        join are two entries, and the last entry wins. The real destination sat
        in the middle of the list and was dropped.
      - one surviving place, and it the destination (rows 307, 1149), which is
        the shape the ledger filed this under. On row 1149 all four frames read
        `S Vosk Dr SE, Pyrnel` against the second leg and nothing at all
        against the first, and the row went to the journal saying the job
        started there.

    The layout is the card's own statement and outranks the list's order, so
    this is consulted first by both find_pickup and find_dropoff. It is not a
    guess about which of two places is likelier to be a shop; it is where Uber
    printed the words.

    `whose` is find_places' own record of which leg each place came off, for
    the same reason laid_out_approach asks it rather than searching the text
    again: the strings have been trimmed by then, and a second search would
    sometimes not find them, which is a refusal that looks like a reading.
    """
    out = [None] * len(places or [])
    if not two_leg_layout(legs):
        return out
    for i in range(len(out)):
        at = whose[i] if whose is not None and i < len(whose) else None
        if at in (0, 1):
            out[i] = at
    return out


def laid_out_approach(legs, places, whose, pickup, dropoff):
    """Which leg the card's LAYOUT calls the drive to the pickup, or None.

    APPROACH_TAIL is a word list and this driver's cards stopped using the
    word. Measured on a real week of 1,166 offers: "away" appears on 0 of
    them, while 110 print the split plainly -

        $26.04
        8 min (3.2 mi)                                <- the drive TO the pickup
        Ostor Chase NW & Ostor Overlook NW, Tellmoor  <- the pickup
        39 mins (25.1 mi)                             <- the trip
        Hale St NE & Ilsen Village Pkwy NE, Solvane   <- the dropoff

    The card's own statement is the ORDER: a leg, the place it arrives at, a
    leg, the place THAT one arrives at. So a leg followed by the pickup's name
    is the drive to the pickup, said positionally instead of in words.

    Not by size. On those cards the first leg is the shorter one on 62 of the
    100 that state both distances, so taking the smaller one would be a guess
    dressed as a reading, and every fourth one would be wrong.

    Refuses wherever the layout is not that, because to_pickup's rule is that a
    wrong split is worse than no split:

      - anything but two legs. A third leg is a stop this shape cannot place,
        and one leg states no split at all.
      - a leg the card called a `total`, which is the whole journey in one
        line and cannot be the approach to itself. It is also what a frame
        holding two delivery cards looks like: on the real week, one such frame
        put two `total` legs and both ends of two different jobs on one
        reading, and this clause is what refuses it.
      - a card that named only one end. 10 of the week's 104 two-leg cards
        read a place off one leg and nothing off the other - a crop that cut
        the bottom off, or a place the reader could not call a place - and
        there is no way to tell which leg the surviving name belongs to.
      - the pickup not sitting against the FIRST leg, or the dropoff not
        against the second. 5 of those 10 print a place before any leg at all,
        which is a layout this rule cannot read and must not pretend to.

    `whose` is find_places' own record of which leg each place came off, so
    this asks that pass's answer rather than searching the text again - the
    strings have been trimmed by then and a second search would sometimes not
    find them, which is a refusal that looks like a reading.
    """
    if not two_leg_layout(legs):
        return None
    # The leg being PUBLISHED has to state its distance.
    #
    # The card prints a pickup-wait line in exactly the place the drive to the
    # pickup goes — first, above the merchant — so `Avg. wait time at pickup:
    # 3 min` was published as the approach: three minutes and no distance at
    # all. leg_travels is the project's test for "is this line a leg", and it
    # was tried here first; it accepts a leg on `lostMiles`, a distance printed
    # beside it that did not read, which is right where the question is whether
    # a card is MISSING a distance and wrong where a number gets published off
    # the answer. One frame whose merchant name fails to read leaves the tail
    # after `3 min` beginning with the bracket of the line below, LEG_LOST_MILES
    # fires, and the wait line looks like a leg — and rpi/accumulate.py ORs
    # `isApproach` across the window, so one such frame in five stamps the card.
    #
    # Costs 2 of this driver's 93 firing cards, and both were already useless:
    # a split with no distance gives a null toPickupMiles, the one field
    # tools/measure_places.js legs() needs, and it marks such a sample
    # `exact: false`.
    #
    # two_leg_layout above has already asked leg_travels of both lines. For
    # THIS leg that call cannot change the answer, because a line failing
    # leg_travels has no distance and this guard refuses it anyway — but it is
    # not dead, because place_ends asks the same predicate and publishes no
    # number, so there the call is the only thing between a wait line and being
    # read as where the job starts. It was briefly deleted while this was the
    # only caller. See two_leg_layout.
    if legs[0].get('miles') is None:
        return None
    # A card that already LABELLED a leg is not skipped here, and the case that
    # decides it is a card whose word and whose layout name DIFFERENT legs.
    # Skipping, the word would win and the trip would be published as the drive
    # to the pickup. Marking both, to_pickup sees two legs claiming to be the
    # approach and refuses - which is the rule it already keeps for damage, and
    # a contradiction between the two things a card says about itself is
    # exactly that. Where the two agree, this marks a flag that is already set.
    # Load-bearing, and the two ports fail DIFFERENTLY without it, which is
    # why it is a clause and not an accident: Python raises `ValueError: None
    # is not in list` from places.index below, while JavaScript returns null
    # harmlessly because indexOf(null) is -1 and whose[-1] is undefined. So no
    # shared-corpus case can catch its removal - only the Python suite can, and
    # this sentence is the record of why.
    if pickup is None or dropoff is None:
        return None
    if whose[places.index(pickup)] != 0:
        return None
    # There is no matching clause for the DROPOFF, and its absence is the
    # measurement. find_dropoff now narrows by the same layout, dropping every
    # entry the card printed at the START end, so what it returns can only sit
    # against the second leg or against no leg at all. And it cannot be the
    # second of those: a place with no leg came off the `Pickup` anchor, and in
    # a single-frame parse a kept place is a contiguous substring of the text
    # it was read from, so find_dropoff's own `_labelled_pickup` skip always
    # matches it. Instrumented over 1,166 real texts and 310 corpus ones: the
    # clause was reached 110 times and saw `1` every time. It was a branch no
    # input could reach, and this project deletes those.
    return 0


def is_complete(pay, minutes, deliver_by=None):
    """Whether a reading is enough to judge an offer on.

    A delivery card is complete without a duration, because its deadline is
    one — but only once something has told it what time it is. rate() fills
    that in; parse() must stay a pure function of its text.

    One function rather than the rule written out wherever it is needed. It had
    been written out twice, and the second copy — in the accumulator, which
    recomputes it after merging frames — was missing the deadline clause. So
    every DoorDash card that gives a deadline instead of a duration parsed as
    complete, went through the accumulator, and came back incomplete: no
    verdict, no journal row, nothing on screen, for a whole shape of offer.
    """
    if pay is None or not (pay > 0):
        return False
    if minutes is not None and minutes > 0:
        return True
    return deliver_by is not None


def is_whole(parsed):
    """Whether a reading has nothing further to gain from another frame.

    Not the same question as is_complete, and the difference is what to do next:
    complete means judgeable, whole means finished. A card missing a leg is the
    same pay over less time, so it always reads *better* than the offer is —
    which is why the loop keeps resampling until this is true, why the voice
    waits for it, and why the offers page sets a partial reading aside.

    Written out by hand in two places before this, and both said `hasTotal or
    legs >= 2`. A delivery card has neither: it states a deadline instead of a
    duration and no legs at all, so every DoorDash offer was permanently a
    fragment — never spoken, always shown with a question mark, flagged with a
    warning that said the opposite of the truth, and left out of every figure on
    the offers page. It was invisible until the accumulator stopped losing those
    cards entirely, and then it was merely wrong about them.

    The deadline branch asks for the distance, which the legs branch gets for
    free. A deadline card with no miles is judgeable — rate() charges no mileage
    for a distance it does not have — and that is gross wearing net's clothes,
    $53.62 against a true $49.79 on the corpus's own fixture. There is no second
    leg to wait for on such a card, so the distance is the one thing another
    frame can still add, and waiting for it is exactly what `whole` is for.
    """
    if not parsed.get('complete'):
        return False
    # Two shapes reach this. A raw parse() carries the legs themselves and no
    # summary; a reading merged across frames carries `hasTotal` and has already
    # trimmed the legs. Both are asked, because the browser scanner judges the
    # first and the rig judges the second, and they must agree about one card.
    # A journey whose legs disagree about having a distance is not finished,
    # however many legs were found. `legs >= 2` below counts legs; it does not
    # ask whether they read. A two-leg card whose second distance came back as
    # "7.3 m1" therefore called itself whole — the loop stopped resampling, the
    # voice spoke it, and the offers page counted it — on a journey credited
    # with 23 minutes and 1.1 of its 8.4 miles. Another frame is exactly what
    # fixes that: the accumulator merges legs across frames for this reason.
    if legs_short_a_distance(parsed.get('legDetail') or [],
                             parsed.get('miles')):
        return False
    # ...and its mirror: a distance the card printed that no leg claimed. The
    # leg that lost its minutes was dropped whole, so the journey is short a
    # time AND short a distance, which flatters the rate twice. Another frame is
    # the answer, exactly as above.
    if parsed.get('shortATime'):
        return False
    # A shop order whose item count did not read is not finished either: the
    # count is what the shopping allowance is charged on, and another frame
    # can still supply it.
    if parsed.get('shop') is True and parsed.get('items') is None:
        return False
    if parsed.get('hasTotal') or any(
            leg.get('isTotal') for leg in (parsed.get('legDetail') or [])):
        return True
    if (parsed.get('legs') or 0) >= 2:
        return True
    # One token, and whether it is half a journey or a whole job is decided by
    # whether the card labelled it — the same question `legs_short_a_distance`
    # asks, for the same reason. Uber labels every leg of a ride (away, trip,
    # total), so a labelled single leg has a sibling that did not read and
    # another frame can still supply it. An unlabelled one is the "2.4 mi ·
    # 20 min" line of a delivery card: a summary of the whole job, not a leg,
    # and there is no second half coming.
    #
    # This was 37 of the driver's own 309 cards, all reading `complete` and
    # never `whole`: shown with a question mark for the life of the offer,
    # never spoken, set aside on the offers page, and resampled until the card
    # went away — for a reading that had the pay, the distance and the time and
    # nothing left to learn.
    legs = parsed.get('legDetail') or []
    if (parsed.get('legs') or 0) == 1 and legs and not legs[0].get('labelled'):
        return (parsed.get('miles') is not None
                and parsed.get('minutes') is not None)
    return (not (parsed.get('legs') or 0)
            and parsed.get('deliverBy') is not None
            and parsed.get('miles') is not None)


# A distance the card printed that no leg claimed.
#
# The mirror of legs_short_a_distance, and the more dangerous half: that one
# catches a leg that lost its miles, this one catches a leg that lost its
# MINUTES — and minutes are the denominator, so losing them makes the rate look
# bigger twice over. The leg goes entirely, taking its distance with it, so the
# journey comes out shorter in both time and miles.
#
# On these cards a bracketed distance belongs to the time printed beside it —
# that is what LEG's own trailing group says. So a bracketed distance sitting
# outside every leg is a leg the reader failed on, and no list of phrases is
# needed to say so.
#
# Five of this driver's 604 cards, from two different causes, and four of the
# five turn a PASS into an ACCEPT:
#
#   $9.05 * 5.00 min (44 mi)    the star rating sits where the duration goes,
#                               "00" reads as zero minutes -> $49.62/hr ACCEPT
#                               against the eight-frame answer of $19.86 PASS
#   $8.07 *% 490 ll min (35 mi) the minutes spelled entirely in stand-ins, which
#                               HAS_DIGIT correctly refuses -> $35.40/hr ACCEPT
#                               against $15.89 PASS
#
# Both refusals are right. What was wrong is that the distance went with them.
#
# The answer is not to guess the missing time. It is to stop calling the reading
# whole: the rig keeps looking, the panel says it has not finished, and the
# accumulator merges a later frame that read the leg properly — which is what
# already rescued three of these five at scan time.
LEG_ORPHAN = re.compile(
    r'\(\s*(' + DC + r'{1,3}(?:[.,]' + DC + r'{1,2})?)\s*m(?:i|ile|iles)\b\s*\)',
    re.IGNORECASE | ASCII)


def _orphan_distances(text, legs):
    """Every bracketed distance the card printed that no leg claimed."""
    spans = [(l['start'], l['end']) for l in legs]
    for m in LEG_ORPHAN.finditer(text):
        # The same real-digit rule the minutes beside it keep: a bracket full of
        # stand-ins is not a distance the card stated.
        if not HAS_DIGIT.search(m.group(1)):
            continue
        if any(start <= m.start() and m.end() <= end for start, end in spans):
            continue
        yield m


def distance_without_a_time(text, legs):
    """True when the card printed a bracketed distance that no leg claimed."""
    for _ in _orphan_distances(text, legs):
        return True
    return False


def untimed_miles(text, legs):
    """How far the leg that lost its minutes was, if the card said.

    The same orphan brackets `distance_without_a_time` counts, read as numbers
    rather than counted — because WHICH leg went missing decides how bad the
    damage is, and the card states that in miles whether or not it labelled
    anything.

    Losing the approach leg costs a journey the two minutes it takes to reach
    the rider. Losing the trip leg costs it the job. Both set `shortATime`, and
    on this driver's own corpus they differ by a factor of eight:

        $16.05 ٣ min (1.1 mi) away 20 min (7.3 mi) trip   -> $48/hr vs a true $42
        $16.05 3 min (1.1 mi) away ٢٠ min (7.3 mi) trip   -> $321/hr vs a true $42

    One reading is worth showing with a hedge on it. The other is the failure
    this project exists to refuse. The orphan's own distance is what tells them
    apart, and it needs no label to read: 1.1 against a journey of 7.3, or 7.3
    against a journey of 1.1.

    The largest, where there is more than one: what is being asked downstream is
    how much of the journey went missing, and the biggest missing piece answers
    it. None when nothing is missing, and ALSO None when an orphan was found and
    would not become a number — those two are told apart by `shortATime`, which
    is true only in the second case. See most_of_the_journey_missing.

    There was no guard here for a token that will not coerce, on the strength of
    a brute force over every token DC can produce. The brute force was run
    against DC case-sensitively and LEG_ORPHAN is compiled IGNORECASE, so the
    class also matches `L` and `q` — for which DIGIT_FIX has no entry and
    to_number answers None. `(3.q mi)` is a bracket this pattern happily
    produces, and with a second orphan already holding a number the comparison
    below was `None > 9.0`: a TypeError out of parse(), on the Pi, where the
    browser port returned 9. A read that raises is a card the rig does not read.

    The lesson is narrower than "always guard": it is that a claim about what a
    regex can produce has to be made against the flags it is compiled with.
    """
    worst = None
    for m in _orphan_distances(text, legs):
        value = to_number(m.group(1))
        if value is None:
            continue
        if worst is None or value > worst:
            worst = value
    return worst


def most_of_the_journey_missing(parsed):
    """True when the leg this reading could not time is bigger than the ones it
    could — so the minutes it is about to divide by are the small half.

    Compared against the distance the reading ENDED UP with, from any source,
    because that is the journey the rate is actually being worked out over. A
    reading holding 2.1 miles of a card that also printed 7.8 has most of the
    job missing; one holding 7.3 of a card that also printed 1.1 has the walk
    to the door missing, which is a hedge, not a refusal.

    Miles it has none of are the same case as miles smaller than the orphan: a
    reading with no distance at all and a 44-mile leg it could not time knows
    nothing about how long this job takes.
    """
    lost = parsed.get('untimedMiles')
    if not isinstance(lost, (int, float)) or isinstance(lost, bool):
        # No number for it. Either nothing is missing — in which case
        # `shortATime` is false and there is nothing to refuse — or a leg IS
        # untimed and its distance would not read either, which is a journey
        # missing a piece of unknown size. Unknown is not small: it is the same
        # case as a reading with no distance at all, below, and it is refused
        # for the same reason. Silently dropping the refusal here is what the
        # first version of this did.
        return bool(parsed.get('shortATime'))
    held = parsed.get('miles')
    if not isinstance(held, (int, float)) or isinstance(held, bool):
        return True
    return lost > held


def leg_travels(leg):
    """Whether this line is a leg of the journey or furniture beside it.

    A leg is part of the journey if it states a distance, if the card labelled
    it one, or if a distance is printed beside it that did not read. A
    minutes-only token with none of those is a wait line, a promo chip or an
    ETA badge — `Avg. wait time at pickup: 3 min` — and reading it as a leg
    switched the mileage cost off on a third of every offer read.

    Asked in two places and written once. legs_short_a_distance has always
    needed it; laid_out_approach needs the same question answered the same way,
    because the card's LAYOUT puts that wait line exactly where the drive to
    the pickup goes — first, above the merchant — so a card printing one had
    its wait published as the approach: 3 minutes, no distance, and nothing
    marked uncertain.
    """
    return (leg.get('miles') is not None or bool(leg.get('labelled'))
            or bool(leg.get('lostMiles')))


def distance_point_lost(legs):
    """True when a leg priced into the journey carries a distance of 10 mi or
    more printed after its time with no decimal point read (find_legs'
    `pointLost`): a distance the reading must not charge until a frame reads
    the point. Asked of one frame's legs by parse() and of the merged legs by
    accumulate.py, so one frame and a window agree about the same card."""
    return any(l.get('pointLost') and l.get('miles') is not None
               for l in legs or ())


def legs_short_a_distance(legs, miles=None):
    """True when a journey is missing a distance one of its legs should carry.

    `miles` is the distance the READING ended up with, from any source, and is
    consulted only for the single-leg case below. None means the reading has no
    distance at all - which is also the default, so a caller that forgets to say
    lands on doubt rather than on a number nobody checked.

    The sum is then a whole journey's *time* against part of its distance, and
    nothing downstream can tell. Every existing guard looks for a distance that
    is too big — `check_distance` catches a lost decimal turning a 6mph errand
    into a 63mph one — and this failure produces one that is too small, which
    reads as an ordinary slow trip and passes every check there is.

    Measured on a rendered card at three times the brightness it was exposed
    for: `20 min (7.3 mi) trip` came back as `20 min (7.3 m1) trip`, so the
    second leg contributed its twenty minutes and no distance at all. The
    reading was 23 minutes over 1.1 miles instead of 8.4, `complete`, `whole`,
    unflagged, and rated — $41.01/hr for an offer worth $35.30/hr, because the
    missing miles are missing *cost*. It errs optimistic, which is the one
    direction that turns a pass into an accept.

    The corpus had an instance of this all along, under a name that says the
    opposite of what it asserted.

    Two legs or more, deliberately, and it does not ask whether any *other* leg
    kept its distance. A first version did, so one leg losing its miles was
    caught and both legs losing them was not — and the second is the worse case,
    since it leaves `miles` as None, which reads as "this card states no
    distance" rather than as damage. Nothing marks it, rate() charges no mileage
    for a distance it does not have, and the row is whole and unsuspicious, so
    its gross rate goes into every median on the offers page beside net ones.
    Measured on `$16.05 25 min (11.q5 mi) away 17 min (3.q mi) trip`, both
    distances mangled: $22.93/hr, whole, unflagged.

    A card printing an ordinary leg always prints its distance beside the time,
    so a leg without one is OCR damage rather than a card shape. A *single* leg
    used to be left alone entirely, because it can be a total — the corpus has
    `$7.09 34 min total`, which states no distance and is a whole journey by
    itself.

    That exemption was never about the COUNT. It was about not being able to
    tell a total from a leg whose distance failed to read, and `lostMiles` is
    what tells them apart: a total prints no bracket where a distance would go,
    and a damaged leg still has one.

    It has to be asked, because once the two-leg hole was closed this became the
    bigger half — 335 of the 337 damaged readings still publishing an optimistic
    rate had ONE leg.

    The `miles is None` guard is the whole risk and the reason this is not
    simply "a single leg with lostMiles". The "Add a delivery" cards have one
    leg whose distance did not read AND a lone distance that the branch in
    parse() recovers a few lines later, so they end up with the RIGHT number.
    Doubting those would throw away a good reading, which this project treats as
    exactly as bad as publishing a wrong one.
    """
    if len(legs) == 1:
        # Not `labelled`: a card that labelled its only leg still says nothing
        # about whether a distance was ever printed beside it, and a total is
        # exactly that shape.
        return bool(legs[0].get('lostMiles')) and miles is None
    if len(legs) < 2:
        return False
    # A leg is part of the journey if it states a distance, if the card labelled
    # it one, or if a distance is printed beside it that did not read. A
    # minutes-only token with none of those is a wait line, a promo chip or an
    # ETA badge — not a leg the reader failed on — and counting it here switched
    # the mileage cost off on a third of every offer read.
    #
    # Their minutes are still counted. The driver really does wait at the
    # pickup, and dropping the time would raise the rate, which is the one
    # direction that turns a pass into an accept.
    #
    # `lostMiles` is the third clause, and without it this rule was unreachable:
    # the label words are ride-card vocabulary this driver's cards do not print,
    # so damage that removed a leg's distance also removed the leg from the set
    # counted here, and the count fell below two. See LEG_LOST_MILES.
    travel = [l for l in legs if leg_travels(l)]
    if len(travel) < 2:
        return False
    return any(l.get('miles') is None for l in travel)


def check_distance(minutes, miles, had_decimal):
    """Guards the one OCR failure that inverts the answer: losing the decimal in
    "3.6 mi" turns a 6 mph errand into a 63 mph one, and the phantom 32 miles
    can swallow the whole fare as mileage cost."""
    if miles is None or not minutes:
        return miles, False, False

    mph = miles / (minutes / 60.0)
    if mph <= MAX_MPH:
        return miles, False, False

    # A missing decimal is the likeliest cause, and only when the reading did
    # not have one. Recovering it must be visible, never silent.
    if not had_decimal and mph / 10.0 <= MAX_MPH:
        return miles / 10.0, True, False
    # Nothing to recover, so the only question left is whether this is a fast
    # trip or a broken number — and those get different answers. See
    # UNREADABLE_MPH: calling a genuine 56 mph highway run unreadable makes
    # rate() charge no mileage at all, which is the one direction that turns a
    # PASS into an ACCEPT.
    if mph <= UNREADABLE_MPH:
        return miles, False, False
    return miles, False, True


def find_deadline(text):
    """"Deliver by 7:15 PM" as minutes since midnight, or None."""
    m = DELIVER_BY.search(text)
    if not m:
        return None
    return time_of_day(m.group(1), m.group(2), m.group(3))


def time_of_day(hour, minute, half):
    """CLOCK_TIME's three groups as minutes since midnight, or None.

    The one place a 12-hour clock becomes a number. The delivery deadline and
    the Trip Planner's "Expected by" both come through here, so noon, midnight
    and an impossible "19:15 PM" are answered once for both.
    """
    hour = int(hour)
    minute = int(minute)
    if not (1 <= hour <= 12) or minute > 59:
        return None
    hour = hour % 12
    if half.lower() == 'p':
        hour += 12
    return hour * 60 + minute


def minutes_until(deadline, now_minutes):
    """How long is left, wrapping across midnight. None if either is missing.

    A deadline that has already passed is not a short job, it is a stale card —
    a screenshot, or a shift left running. Wrapping treats "deliver by 00:15"
    read at 23:50 as twenty-five minutes, which is right, and leaves anything
    beyond a normal delivery window for the sanity bounds to refuse.
    """
    if deadline is None or now_minutes is None:
        return None
    left = deadline - now_minutes
    if left < 0:
        left += 24 * 60
    return float(left)


# When two readings are one address.
#
# Merging the addresses seen across a window of frames is what stops a frame
# that lost the map to glare from erasing one that had it — and, done on exact
# strings, it invents journeys. Two frames one comma apart give "Vosk Pkwy NW,
# Ivyhame" and "Vosk Pkwy NW Ivyhame", both survive an exact-match dedupe, and
# the offers page joins places with an arrow: one address rendered as a two-stop
# route that never happened. That is worse than the missing address the merge
# was added to fix, and the behaviour it replaced could not produce it.
#
# Calibrated on one real shift's 61 distinct addresses. One address a single OCR
# slip apart scores 0.889 and up; the two genuinely different ends of a card, over
# all 21 two-place cards in that shift, score 0.595 and down. Same street with a
# different town — the nearest thing to a hard case — sits between at 0.606 to
# 0.875. There is a lot of room in that gap, so the line is drawn at 0.90 and the
# cost of being wrong is one row showing an address twice rather than a route
# nobody drove.
PLACE_SAME = 0.90

# A truncated read is the front of the whole one. Ratio alone is poor at this —
# "Vosk Pkwy NW" against "Vosk Pkwy NW, Ivyhame" scores 0.74 — so containment
# gets its own rule, with a floor so a fragment cannot swallow a real address.
PLACE_PREFIX_SHARE = 0.7

PLACE_KEY = re.compile(r'[^0-9a-z]+', ASCII)


def place_key(value):
    """An address with everything OCR argues about taken out of it."""
    return PLACE_KEY.sub('', (value or '').lower())


def same_place(a, b):
    """Two readings of one address, rather than two addresses.

    Deliberately not used by find_places: within a single frame the exact match
    is what the JavaScript port also does, and the two are held to the same
    answers by the shared corpus. This is about the *union across frames*, which
    only the Pi does.
    """
    key_a, key_b = place_key(a), place_key(b)
    if not key_a or not key_b:
        return key_a == key_b
    if key_a == key_b:
        return True
    short, long = sorted((key_a, key_b), key=len)
    if (long.startswith(short)
            and len(short) >= len(long) * PLACE_PREFIX_SHARE):
        return True
    return difflib.SequenceMatcher(None, key_a, key_b).ratio() >= PLACE_SAME


def merge_place(places, value):
    """Add one address to a list, unless it is one of them read again.

    Keeps the longer of the two where they are the same place: a truncated read
    is the common failure, so more characters is more of the address.

    Returns the INDEX the value ended up at, so a caller keeping a second list
    beside this one can keep it in step. It used to return `places`, which both
    callers discarded. The index matters because accumulate.py now carries
    which end of the job each entry is, and working that out a second time from
    the strings would be a second copy of this rule — free to disagree with it
    on exactly the frames where the two readings are furthest apart, which is
    where the answer is needed.
    """
    for i, seen in enumerate(places):
        if same_place(seen, value):
            if len(value) > len(seen):
                places[i] = value
            return i
    places.append(value)
    return len(places) - 1


def _inside_a_bracket(value, at):
    """Is `at` inside a bracket the card opened and closes again?

    A merchant's branch address is bracketed and wraps across two lines. The
    crop takes the card's own border with it, and the border comes back from
    the reader as a pipe at the head of the continuation line — so a pipe
    standing between a `(` and its `)` is the frame's edge, not a divider
    between two places. Splitting there cuts the merchant in half and welds
    its tail onto whatever follows, which is the whole fault this answers.

    The bracket has to CLOSE, and that clause is load-bearing rather than
    caution: an unclosed `(` is as often one the camera made out of sludge,
    and without the clause one of those switches the pipe stopper off for the
    rest of the line. Measured on a real frame of this driver's —
    `22min(@smi total a / Asian Garden a / . | I Elderberry Dr NW & ...` —
    the loose version stores `'(@smi total a Asian Garden'` as a place.
    """
    if value.count('(', 0, at) <= value.count(')', 0, at):
        return False
    return value.find(')', at) >= 0


def _the_route_line(value, at):
    """Is the pipe at `at` the card's route line, at the head of a line that
    finishes the place above it?

    An Uber Eats card draws a line down its left edge from the pickup's dot to
    the destination's, and the reader returns it as a pipe at the head of
    whichever lines it crosses. Where that line STARTS a place — the
    destination, after the merchant — the pipe is a divider and is split on,
    as it always was. Where it FINISHES one, it is the drawing, and two such
    lines are what this reads:

        Los Portales Mexican Restaurant      Nova sushi bar Asian bistro
        | (Dorvan)                           | (Tuckmead)
        Rook Creek Xing & River Run Dr,      Gorvennic Ct NE & Hartlow Way
        Dorvan                               | NE, Ashenhaven

    The merchant's bracketed branch: split there, the merchant's name — which
    names no street — was not kept, and the branch was read fused to the
    destination, `(Dorvan) Rook Creek Xing & River Run Dr, Dorvan`, as the
    PICKUP with no dropoff. On the owner's week that was every reading of rows
    86, 643, 891 and 904 that caught the line as a pipe — the panel's first
    reads of 643, 891 and 904, and the journal row of 86 once the Matching
    chip stopped pushing it over MAX_PLACE — and readings of 92 and 293; the
    fused entry went into each row's places. The bracket has to close, for
    _inside_a_bracket's reason.

    And the address's own last word and its town, wrapped onto the line below:
    split there, `NE, Ashenhaven` was stored as a place of its own, and on rows
    61, 277 and 309 it was the published DROPOFF — `Ln, Gorrel Springs`, `NW,
    Tellmoor`, `SW, Harrowen` — with the street it belongs to filed beside it.
    A word of one to four letters (a compass point, `Ln`, `Way`, the reader's
    `Tri` for Trl), a comma, and a town by PLACE_TOWN: the parser's one rule
    for what a town is. Row 277 now publishes its whole address. Row 309 does
    not: the reader put an `i` and an `F` between its pipe and `SW, Harrowen`,
    which this does not read through. Row 61 publishes no place at all — its
    joined merchant and address, `Sugar Shane's I Georgia State Route 360 &
    Lyre Tree Ln, Gorrel Springs`, is over MAX_PLACE with no seam the junction
    rule can find — where it published a merchant fused to half a street as
    the pickup and `Ln, Gorrel Springs` as the dropoff.

    Measured on the owner's 6,657 frames and stored texts: the branch on 42
    readings of 12 rows, the last line on 22 readings of 16.
    """
    rest = value[at + 1:].lstrip()
    if rest.startswith('('):
        return rest.find(')') > 0
    return bool(PLACE_LAST_LINE.match(rest))


def _a_border(value, at):
    """Is the pipe at `at` part of the card's drawing rather than a divider?

    One question, asked by both the stopper and the split below, so the two
    cannot disagree about which pipes end a place.
    """
    return _inside_a_bracket(value, at) or _the_route_line(value, at)


def _cut_at_tail(value):
    """Cut a place at the first stopper, with the card's border marks removed.

    `PLACE_TAIL.split(value)[0]` was what this replaced, and it cannot tell a
    border from a divider, because split does not know where the match was.
    """
    out, at = [], 0
    for m in PLACE_TAIL.finditer(value):
        if m.group(0) == '|' and _a_border(value, m.start()):
            out.append(value[at:m.start()])
            at = m.end()
            continue
        return ''.join(out) + value[at:m.start()]
    return ''.join(out) + value[at:]


def _divider_bar(value):
    """The first pipe that divides two places, or -1.

    The pipe split below it stays exactly as it was for every card that has a
    real divider — it was added for a disagreement between the phone and the
    rig on 21 of 309 cards, and this must not undo it.
    """
    at = value.find('|')
    while at >= 0:
        if not _a_border(value, at):
            return at
        at = value.find('|', at + 1)
    return -1


def _closes_what_it_never_opened(value):
    """A `)` with nothing opening it: half of one field welded onto another.

    Nothing here can say where the seam was, so the place is refused rather
    than repaired. Repairing it — cutting everything up to the stray `)` — was
    tried and measured on this driver's week: the stray sits past position 20
    on 7 of them, where it is icon-row sludge rather than a seam, and
    `'McTavish Cir & Merrick Dr, . . Harloweville s ED) 5-10 bags'` becomes
    `'5-10 bags'`. A name invented out of a bad reading is the thing this
    parser refuses everywhere else.

    ONE DIRECTION ONLY, and this is the line a reader will want to
    symmetrise. An unmatched `(` is the ordinary end of the 130-character leg
    window landing inside a merchant's bracket, and refusing those costs 29 of
    the 500 dropoffs and 8 of the 1,080 pickups this parser reads off the
    owner's 1,166-offer week — clean addresses, every one: 'Pondfield Ct &
    Pondfield Walk, Harrowen', 'Lonely Mountain Dr SE, Ivyhame'. Measured, by
    making it symmetrical and counting. Do not.
    """
    depth = 0
    for ch in value:
        if ch == '(':
            depth += 1
        elif ch == ')':
            if depth == 0:
                return True
            depth -= 1
    return False


def _scrap(token, keep):
    """One token of the icon row or the map's edge: nothing but marks, or one
    or two characters that are not in `keep`. See PLACE_TRAIL_KEEP."""
    core = PLACE_EDGE.sub('', token)
    return not core or (len(core) <= 2 and core.lower() not in keep)


def _town_past_scraps(value):
    """`value` with the scraps between its last comma and what follows taken
    out, where what comes before that comma is an address. See ends_at_town,
    which asks it only when the town did not follow the comma, and
    PLACE_ENDS_AT_TOWN for what it does to the owner's week.

    A scrap is trim_place's: marks, or one or two characters that are not a
    word an address ends on (PLACE_TRAIL_KEEP), so `…Ct, ; St Marys` keeps its
    `St`.

    Only an address's comma: the reader puts commas in the middle of a
    merchant's line too, and row 397 of the owner's week reads `Come-N-Get It
    1 ' , ' Fold Ridge Dr NE & Farm Valley Dr`, where skipping to the first
    capitalised word took `Fold Ridge` for a town and cut the street off.
    """
    head, comma, rest = value.rpartition(',')
    if not comma or not looks_like_a_place(head):
        return value
    words = rest.split()
    while words and _scrap(words[0], PLACE_TRAIL_KEEP):
        words.pop(0)
    return head + ', ' + ' '.join(words)


def trim_place(value):
    """One address, with the card's furniture taken off both ends.

    An anchor says where a place *starts*; nothing on the card says where it
    stops, so what got stored was the address plus whatever the layout printed
    next to it. Cut at the furniture, drop the prefix, then take the icon-row
    scraps off each end a token at a time. See PLACE_TAIL.

    Parentheses survive on purpose: a branch address is printed inside them —
    "Dollar General (925 Merlah Rd Nw)" — and taking the closing one off leaves
    a dangling bracket and a name that reads as truncated.
    """
    # The front first, and the tail after. Order matters: a pipe ends a place,
    # but `oN | Vosk Pkwy NW, Tellmoor 'a` is a pipe with the sludge on the
    # *near* side of it, and cutting there first threw the address away and
    # kept the "oN".
    parts = (value or '').split()
    while True:
        while parts and _lead_scrap(parts[0]):
            parts.pop(0)
        # Two prefixes happen — "total Pickup Papa John's" — and the second is
        # only at the front once the first has gone.
        shorter = PLACE_JUNK.sub('', ' '.join(parts).strip()).strip(' .,-;:|').split()
        if shorter == parts:
            break
        parts = shorter

    parts = _cut_at_tail(' '.join(parts)).split()
    while parts and _scrap(parts[-1], PLACE_TRAIL_KEEP):
        parts.pop()
    return ' '.join(parts).strip(' .,-;:|')


# A run of symbols in a place's name, which is a script the reader has no
# letters for. The owner's 17 Nov evening had a store printed with Chinese
# characters after its name, and the reader made them "#@%&": the offers page
# and the panel's title read "<Store> Kitchen #@%& (<Neighbourhood>)" (the
# suites' invented "Lucky Dragon Kitchen" stands in for it). Two or more of
# the marks no name or street is spelled with, together, go — a lone "&" between
# words stays ("Bread & Butter"), and so does every mark a name or an address
# does use: an apostrophe, a bracket, a hyphen, a point, a slash, a comma, a
# "#" before a number ("Store #12"). ASCII and a few of OCR's own glyphs only,
# named one by one, so the two ports cannot disagree about what a letter is.
# Display only: no payout, minutes or miles is read from a name, and over the
# 708 distinct texts in cases.json and sequences.json no place moves.
SYMBOL_RUN = re.compile(r'\s*[!"#$%&*+:;<=>?@\[\]\\^_`{|}~©®°¢£¥§¤«»¬±¶•]{2,}\s*', ASCII)


def symbol_runs_out(value):
    """A place's name with its runs of symbols taken out (SYMBOL_RUN)."""
    return SYMBOL_RUN.sub(' ', value).strip() if value else value


# A name the card put a bracket after — "Kroger (Merlah Square)", "GoPuff
# (Drive)", "McDonald's® (Moss Green)". That is how these cards write a shop,
# and it was described here as the one thing that distinguishes the place a
# job STARTS from the place it ENDS. It is no longer the only thing, and row
# 113 of the owner's week is why: the bracket got it wrong there while the
# card's own layout got it right. See place_ends, which the two find_* scans
# now narrow by; the bracket rule runs inside that narrowing rather than ahead
# of it.
PLACE_IS_A_SHOP = re.compile(r'\([^)]{2,40}\)\s*$', ASCII)


# A cross-street corner with its town, "<street> & <street>, <town>", and no
# bracket before the town: Uber's way of printing where a delivery ENDS. The
# store is a name, often "Store (n street)", and its bracket may hold an "&" of
# its own ("Hooters (Old 88 Hwy NW & N Wilbert Rd)"), which is why a bracket
# before the town refuses. The JavaScript twin is CORNER_PLACE; see
# corner_ends.
CORNER_PLACE = re.compile(
    r'^[^()&,]*[A-Za-z][^()&,]*&[^()&,]*[A-Za-z][^()&,]*,[ \t]*[A-Za-z]', ASCII)


def corner_ends(places, ends, totals):
    """`ends` with every corner (CORNER_PLACE) marked the trip's end, 1, on an
    Uber DELIVERY card: one whose leg is a "total" ("24 min (3.6 mi) total"),
    which a ride card never prints.

    The owner, 20 Oct 20:44: the held card's store line was lost by the
    reader, and its only place, "<Del Lago> Cir NW & <Ellison> Lakes Dr NW,
    Tellmoor", was taken as the pickup — fields.pickupAddr from 'card', the
    dropoff null. On an Uber delivery card a corner is always the dropoff end.
    So it is never the pickup there, and with no store read the pickup stays
    None. A RIDE card's pickup IS a corner (the rider's), and it prints no
    total, so it is not asked; nor is DoorDash's stops card, which names its
    stores itself (find_stores).

    Carried as `placeEnds`, so the window (rpi/accumulate.py) narrows its
    merged list by it as by the layout. MEASURED over the shared corpus's 591
    texts (tests/fixtures/cases.json, every case with text): 6 change, none
    a ride card. Three are a corner alone after a store the reader lost
    ("Sapriole Dr NE & Pritchel Rd, Harrowen", twice "Elderberry Dr NW & Ruby
    Lee Dr, Ivyhame"), now the dropoff with no pickup, as asked. Three are a
    store glued to its customer's corner in one place ("Papa Mario Pizza Kirk
    Ln NW & Lorn View Ct, Dorvan"), now the dropoff where it was the pickup:
    wrong either way, and the corner in it is where the job ends.

    Every other place's end is None there: a card that printed a "total" is
    never the two-leg layout (two_leg_layout refuses a total leg), and
    place_ends says nothing off any other. So `ends` is only passed back when
    there is no total."""
    if not totals:
        return ends
    return [1 if CORNER_PLACE.search(p) else None for p in places or []]


# The card's own word for where a job starts. A place printed right after it is
# a pickup however it is named — "@ Pickup Crumbl", "Retail pickup GoPuff" — and
# brackets have nothing to do with it.
# Between the label and the shop there is nothing but marks — "@ Pickup |",
# "@ Pickup 3)", the icon row the crop catches. Between the label and a LATER
# leg's address there is always a leg, and a leg is spelled with letters:
# "at pickup: 1 min 10 mins (4.6 mi) N Vosk Pkwy NW". So "no letters in
# between" is the whole discriminator, and it is the card's own layout rather
# than a list of separators.
PICKUP_LABEL = re.compile(r'\bpick\s?up\b[^A-Za-z]*$', re.IGNORECASE | ASCII)


# --- the address the card will not show you until you have taken the job ------
#
# 106 of the driver's 604 offer cards print "Customer dropoff" and no address at
# all: Uber does not say where the job ends until it is accepted. That is 18% of
# every card the rig sees, and it is what drives 39% of the pairs where the
# stacking advice can say nothing. No parser reaches an address that is not on
# the screen, so this reads the screen that comes AFTER the accept.
#
# The anchor is a two-letter state code followed by five digits. It is the one
# part of a US address that is short, positional, and CHECKABLE — "GA 90727" is
# a state and a ZIP or it is not, where a street name misread by one letter is
# still a perfectly plausible street name and nothing downstream can tell.
#
# That checkability is the whole reason this is worth doing at all. The
# alternative on the table was sending the address to a geocoder, and a geocoder
# returns a confident coordinate for "Daffodll Ln" as readily as for the real
# one — a wrong distance wearing decimal precision, which is the failure this
# project refuses above all others. Here a state that is not a state, or a ZIP
# that is not five digits, produces None and the rig says it did not read it.
ZIP = DC + r'{5}'

# The fifty states, DC and the inhabited territories. A list, and deliberately
# one: the rule against phrase-lists is about lists that do not generalise to
# the next card — merchants, towns, the words a promo chip happens to use. This
# alphabet is closed, national, and older than the app. It is also doing the
# opposite job to a phrase-list: it is here to REFUSE, so an OCR misread lands
# on "no address" rather than on a confident wrong one.
STATES = set((
    'AL AK AZ AR CA CO CT DE FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS '
    'MO MT NE NV NH NJ NM NY NC ND OH OK OR PA RI SC SD TN TX UT VT VA WA WV '
    'WI WY DC AS GU MP PR VI'
).split())

# "…, Gorrel Springs, GA 90727" and the ZIP+4 form. The city is taken back to a
# comma or the start, because that is where a US address puts the break; the
# street is whatever preceded it, and is kept only for showing.
#
# TOWN is the town's own words, named so the Trip Planner's "Harrowen, GA" line
# (see PLANNER_TOWN) is held to the same idea of a town as this.
TOWN = r'[A-Za-z][A-Za-z.\'’-]*(?:\s+[A-Za-z][A-Za-z.\'’-]*){0,3}'
# ...and only where a word begins. Without the lookbehind every letter of a run
# was a start: TOWN ran to the end of the run, found no comma, and gave the run
# back one letter at a time, so a run of n letters cost n²/2 — measured on this
# machine, 1.71 s for ADDRESS over 8,000 "l"s, and nearly 0.5 s for each of the
# four calls the scanner makes per read on 4 kB of them; a striped texture reads
# as exactly that. A town found starting inside a run of letters is found from
# the run's first letter first, the same span to its right, and finditer takes
# the leftmost — so no match moves, with one exception it cannot see: a ZIP
# whose last character read as a letter (DC) with the next town glued straight
# onto it, where finditer used to start the second address at that town's
# first letter. No text on file is that shape: the matches are the same over
# 17,970 texts (the corpus, the 12 Oct shift's journal and unparsed reads, and
# 5,000 of them mutated), and so is every answer offer-parser.js gives on them
# and on their 199,638 lines, where the same lookbehind went in. The time is
# held by rpi/test_parser.py ("the parser reads a 4 kB letter run …").
ADDRESS = re.compile(
    r'(?<![A-Za-z])(' + TOWN + r')'
    r'\s*,\s*([A-Za-z]{2})\s+(' + ZIP + r')(?:\s*-\s*' + DC + r'{4})?(?!\d)',
    ASCII)

# A house number and a street, taken only to show the driver what was read. It
# never decides anything, so it is the loosest rule here — but WORDS, not
# "anything but a comma". A card printing "28 min (11.2 mi) total 100 Tullmont
# Ct" satisfies the loose version from the "28", and the driver is shown the
# offer's own arithmetic dressed up as a street name.
#
# ...and a house number starts a word. DoorDash's "Deliver to <name>" sheet
# puts the customer's name straight in front of the door, and this reader
# takes "o" and "s" for 0 and 5 (DC): "Deliver to Sal Os A / 12 Elm Dr" gave
# the street as "os A 12 Elm Dr" off the end of the name, the held order's end
# had no house number, and it never routed (owner's snap, 23 Oct). Measured
# over 31,701 texts on file: two answers move, both the same read, "l a 2440
# ..." becoming the number it should have been.
STREET = re.compile(
    r'(?<![A-Za-z0-9])(' + DC + r"{1,6}\s+[A-Za-z][A-Za-z.'-]*"
    r"(?:\s+[A-Za-z0-9.'-]+){0,4})\s*$", ASCII)

# A single letter standing alone in front of a town is the icon row, not a word:
# "l Solvane", "j Gorrel Springs", "} Harrowen". PLACE_TOWN in advice.js already
# tolerates exactly this, and the two have to agree about what a town is called
# or the same place read twice compares unequal to itself.
CITY_JUNK = re.compile(r'^(?:[A-Za-z]\s+)+', ASCII)

# Where a street stops and a town starts, when the address did not say with a
# comma — which is the case to expect, not the exception: a screen puts the
# street and the town on two lines and `normalize` joins them with a space.
#
# The USPS street-suffix abbreviations, and a list for the same reason STATES is
# one: closed, national, older than the app, and here to draw a line rather than
# to recognise a place. Without it "1234 Daffodil Ln Gorrel Springs, GA 90727"
# has no grammar for where the street ends, and the town comes out as "Daffodil
# Ln Gorrel Springs" — which two readings of the same street would disagree
# about. The optional trailing quadrant is part of the street, not the town:
# "Morvaine Rd NW Tellmoor".
STREET_SUFFIX = (r'st|street|rd|road|dr|drive|ln|lane|ave|avenue|blvd|boulevard|ct'
                 r'|court|way|pkwy|parkway|cir|circle|trl|trail|hwy|highway|ter|terrace'
                 r'|pl|place|xing|crossing|sq|square|loop|run|walk|path|row|bnd|bend')
STREET_ENDS = re.compile(
    r'\b(?:' + STREET_SUFFIX + r')\b'
    r'\.?(?:\s+(?:NW|NE|SW|SE|N|S|E|W))?\s+', re.IGNORECASE | ASCII)


def a_zip(token):
    """Five characters as a ZIP that is in use, or None.

    `fix_digits` first: the ZIP is five characters of small type through a
    lens, and "9O727" is this OCR's commonest confusion, not a different
    number. 00501 is the lowest ZIP in use and 99950 the highest; five digits
    outside that are a phone fragment or an order id, not a place. One rule for
    find_address and the Trip Planner's town line both.
    """
    digits = fix_digits(token)
    if not digits.isdigit() or len(digits) != 5:
        return None
    return digits if 501 <= int(digits) <= 99950 else None


def find_address(text):
    """A full street address off a post-acceptance screen, or None.

    Returns {'line', 'street', 'city', 'state', 'zip'} — `line` is what to show
    and what to store, `zip` is what the geography is actually decided on. See
    Advice.area: a ZIP is a few square miles, where "same town" in Solvane is a
    hundred and thirty-five of them and 44% of this driver's dropoffs are in
    Solvane.

    Refuses far more readily than the rest of this file, and on purpose. Every
    other rule here is reading a card the driver can also see and is deciding a
    number they can sanity-check; this one is filling in a fact they cannot
    check later, against an offer that has not arrived yet. So a state that is
    not a state, or five digits that are not a plausible ZIP, is None.
    """
    return _find_address(text)[0]


def _find_address(text):
    """find_address's answer, where in normalize(text) its town ends — which is
    what address_stop asks the labels in front of it about — and where the
    address before it ended (0 when it is the first), which is what
    address_under_dropoff asks. One walk for all three, so they can never
    disagree about which address is the one."""
    if not text:
        return None, None, 0
    text = normalize(text)
    best = None
    best_end = None
    best_after = 0
    after = 0          # where the previous address ended; see `head` below.
    for m in ADDRESS.finditer(text):
        state = m.group(2).upper()
        # The ZIP gets `fix_digits` (see a_zip). The state gets no such help —
        # two letters have no digits in them, and "6A" corrected to "GA" would
        # be inventing the one token that is here to refuse.
        digits = a_zip(m.group(3))
        if state not in STATES or digits is None:
            continue
        city = CITY_JUNK.sub('', re.sub(r'\s+', ' ', m.group(1)).strip(' .,'))
        if len(city) < 3:
            continue
        # ...but only call it a city when the address said where it began. A US
        # address separates the street from the city with a comma; without one,
        # "1234 Daffodil Ln Gorrel Springs" gives no grammar for where the
        # street stops, and the group takes up to four words back — so the town
        # comes out as "Daffodil Ln Gorrel Springs" and two readings of the same
        # street disagree about where they are.
        #
        # There is no honest way to split it, so it is not split. The ZIP is
        # what the geography is decided on and it is unaffected; `line` still
        # shows the driver everything that was read, and `city` — the field
        # anything downstream would treat as a town — is None rather than a
        # guess. Per-field refusal, the same as a leg that keeps its minutes
        # and gives up its distance.
        # Where the city begins in the original text — which is not where the
        # group begins when the group swallowed the street.
        city_at = m.start(1)
        before = text[after:city_at].rstrip()
        if before and not before.endswith(','):
            # ...unless the street named its own end. Take the LAST suffix in
            # the group: "Old Mill Rd Gorrel Springs" has one, and a town that
            # happens to contain one — "Gorrel Springs Rd Harrowen" — puts the
            # real break at the later of the two.
            split = None
            for s in STREET_ENDS.finditer(m.group(1)):
                split = s.end()
            if split is not None and len(m.group(1)) - split >= 3:
                city_at = m.start(1) + split
                # CITY_JUNK here as well as on the comma path above. The icon
                # row lands between the street and the town whichever way the
                # address was punctuated, and this is the path the code itself
                # calls "the case to expect": a screen puts the street and the
                # town on two lines and normalize joins them with a space.
                #
                # Stripped only here and not there, "800 Garrest St NW l
                # Solvane, GA 90818" gave the town as "l Solvane" - which
                # PLACE_TOWN in advice.js cannot read at all, because its junk
                # allowance covers a single UPPERCASE letter and not a lowercase
                # one. area() then returns no town and the geography goes SILENT
                # on exactly the orders the scan was added to rescue.
                city = CITY_JUNK.sub(
                    '', re.sub(r'\s+', ' ', text[city_at:m.end(1)]).strip(' .,'))
            else:
                city = None
        # From the end of the previous address, never before it. A screen
        # listing two stops puts a ZIP between them, and a street search over
        # the whole head reaches back across it: "…GA 90839 then 12 Oak Ln"
        # was stored as the street.
        #
        # Up to where the CITY starts, not where the match does, so the half of
        # the group that turned out to be the street is still shown as one.
        head = text[after:city_at].rstrip(' ,')
        street = STREET.search(head)
        street = re.sub(r'\s+', ' ', street.group(1)).strip(' .,') if street else None
        # (Its quadrant read with a slip of the W mended: QUADRANT_SLIP.)
        street = quadrant_slip(street)
        # What to show, as opposed to what to decide on. When the city could not
        # be trusted, the driver still gets everything that was read — they are
        # looking at this to judge whether the scan worked, and "GA 90727" does
        # not tell them that. `city` stays None either way, so nothing
        # downstream treats the unsplit text as a town.
        line = ', '.join([p for p in (street, city) if p]
                         + ['%s %s' % (state, digits)]) if (street or city) \
            else re.sub(r'\s+', ' ', m.group(0)).strip(' .,')
        found = {'line': line, 'street': street, 'city': city,
                 'state': state, 'zip': digits}
        best_after = after
        after = m.end()
        # The LAST one on the screen. A navigation screen shows where you are
        # going, and anything above it — a pickup already made, a previous stop
        # — comes first. Same reasoning as find_dropoff, which takes the last
        # place a card names for the same reason.
        best = found
        best_end = m.end(1)
    return best, best_end, best_after


# WHICH STOP the screen printed an address under.
#
# find_address reads `, ST ZIP` out of free text and is blind to what the
# screen calls the place. That was safe while the only screens with a ZIP and
# no payout were navigation screens, which name one place and label it
# "Dropoff". Uber's Trip Planner changed that: its PICKUP blocks print the
# restaurant's address with a ZIP — "Address / <street> NW, / Tellmoor, GA
# 90744" on the rig's own photograph of one, two pickups above "Dropoff • 1
# order", the dropoff block closed and naming nobody's door.
#
# What happened on shift: the card box caught the planner scrolling, the crop's
# top edge cut between the first pickup's street line and its town line, and no
# stop header in that read matched PLANNER_STOP — so find_planner said "not a
# planner", find_address took "Tellmoor, GA 90744" as the last address on the
# screen, and it went out UNPROMPTED. The held order had no destination, an
# unprompted sighting may fill a blank (server.js), and the panel and
# /api/status then held a $28.08 order as ending at the restaurant's town with
# `dropoffScanned: true` — a confidently wrong destination nobody asked for.
#
# The label is the grammar that says which end an address is. Read BACKWARDS
# from the address, the nearest one wins: "Pickup ... Dropoff 12 Oak St, ..., GA
# 90701" is a dropoff, "Dropoff ... Pickup ... Address ... GA 90744" is not.
# Searched up to the end of the town, not to the start of the street, because
# TOWN can swallow a word straight in front of it ("Dropoff Ivyhame, GA") and a
# label it swallowed still came first.
#
# "Picked up" is not a pickup label — it is what a delivery screen says once the
# food is in the car — and the pattern does not reach it. "Deliver by" is a
# deadline, not a label, and is not a dropoff one.
ADDRESS_STOP = re.compile(
    r'\b(?:(pick ?-?up|picking up)|(drop ?-?off|deliver(?:ing)? to))\b',
    re.IGNORECASE | ASCII)


def address_stop(text):
    """'pickup' or 'dropoff': the stop label nearest in front of the address
    find_address takes off `text` — or None, when no label precedes it or there
    is no address at all. What a caller does with None is its own policy; see
    digest() in scan_pi.py, where an address nobody asked for needs 'dropoff'.
    """
    return _address_label(text)[0]


def address_under_dropoff(text):
    """True when the address find_address takes off `text` is printed under a
    Dropoff label IN ITS OWN STOP BLOCK: the nearest label in front of it says
    dropoff, and no other address sits between that label and this one.

    The second half is what address_stop does not ask. "Dropoff / 12 A St,
    Town, GA 90701 / ... / 34 B St, Town, GA 90702" puts the last address under
    the same nearest label as the first, but the label's address is the first;
    the second belongs to whatever block the screen has scrolled into that did
    not print its header. This is the test an address nobody pressed ⌖ for has
    to pass to be filed over the held order's own end — see digest() in
    scan_pi.py and the dropoff branch in server.js.
    """
    kind, at, after = _address_label(text)
    return kind == 'dropoff' and at >= after


def _address_label(text):
    """(kind, where the label starts, where the address before ended): the
    nearest stop label in front of find_address's answer, for address_stop and
    address_under_dropoff — (None, None, 0) with no label or no address."""
    found, end, after = _find_address(text)
    if found is None:
        return None, None, 0
    kind = None
    at = None
    for m in ADDRESS_STOP.finditer(normalize(text)[:end]):
        kind = 'pickup' if m.group(1) else 'dropoff'
        at = m.start()
    return kind, at, after


def planner_furniture(text):
    """True when `text` carries a line only Uber's Trip Planner prints — its
    title, an "Expected by" time, a line opening "Address" — whether or not a
    stop header read. Those three and no more, because those are the three the
    measurement behind PLANNER_STOP covers: over the owner's week, 6,657 frames
    and stored texts, not one carries any of them. "Waybill" was not counted
    there and is left out here."""
    lines = _planner_lines(text)[0]
    return any(PLANNER_TITLE.match(l) or PLANNER_ADDRESS.match(l)
               or PLANNER_EXPECTED.search(l) for l in lines)


# --- the stops on Uber's Trip Planner -----------------------------------------
#
# After an accept the driver can open Uber's Trip Planner, which lists the stops
# of the trip in order — several pickups and dropoffs when orders are stacked.
# Every stop is a block laid out the same way:
#
#     Dropoff • 1 order
#     Pat Q.
#     Expected by 4:18 PM
#     Address                  <- this and what follows only while the block
#     4821 Kestrel Dr             is open; a closed one stops at the time
#     Harrowen, GA
#     View details
#
# find_address cannot read it and is right not to. There is no ZIP on this
# screen, and the ZIP is what makes find_address's answer refusable in free
# text. Measured on the rig's own live view of a planner, through the read path
# (fit_for_ocr to 1800, to_grey, preprocess, ocr_lines): find_address -> None.
#
# What the screen has instead is its own grammar, and the grammar is the anchor.
# An address is taken only where the app labels one — "Address", then a street
# line, then a "Town, ST" line — inside a block the app headed as a stop. Free
# text is never read this way, so a map label like "89 Gristy Drive" is no
# closer to the panel than it was.
#
# The stop header is the recogniser. Over the owner's week, 6,657 frames and
# stored texts, not one carries a stop header, the "Trip Planner" title,
# "Expected by", or a line opening with "Address". The nearest thing is
# DoorDash's "Pickup / Wasabi (2 orders)": 367 frames carry an order count,
# every one of them in brackets and not one straight after a Pickup or Dropoff
# label, and the header admits neither. The title is not asked for:
# it is the one line the planner shares with no stop, and alone it says nothing
# worth showing.
#
# The glue between the word and the count is the app's bullet, which the reader
# renders as a glyph — "Dropoff-1 order" on the rig's own reading — or loses.
# Up to three glyphs that are neither space nor word, the same allowance
# DELIVER_BY gives Uber's bullet, and never a bracket.
#
# ...or ONE LETTER, standing alone between the word and the count. The bullet
# is a dot a few pixels across, and this reader turns marks that size into
# letters: the stop's icon came back as "Oo" and "oS" on the shift's reads of
# a stacked trip's planner, and the scroll bar as "he", "S" and "E" (see
# _planner_address). The whole-screen text of the read that lost that trip's
# second pickup and its dropoff was not kept, so which glyph cost those two
# headers is not known; a letter is the misreading this reader is on record
# making of a mark that size, and a header that does not match is a stop that
# vanishes with its lines filed under the stop above. A lone letter between
# "Pickup" and a one- or two-digit count followed by "order" is still nothing
# DoorDash prints: its count is in brackets, and the bracket is still refused.
#
# ...and the phone's edge in front, or the word's first letter lost (the
# owner's planner reads of 22 Oct: "x Pickup +1 order x" with the bezel
# before it, and "ropoff - 1 order" with the D gone). The edge word is
# PLANNER_EDGE_WORD's, one or two letters and a mark or two then a space,
# defined here for the header and used by the label and the link below. The
# lost letter only on "Dropoff": the kind is told by the word's first letter
# (P a pickup, anything else a dropoff), and "ickup" would be read as one.
# The count and "order" are still wanted, which no other line of the app's
# prints. With the edge word in front the header must be written as the
# planner writes it, "Pickup" or "Dropoff", one word: Uber's pickup screen's
# button "Pick up 1 order" with the cloth before it ("Wa Pick up 1 order",
# twice on the 22 Oct journal) is no stop.
PLANNER_EDGE_WORD = r'(?:[A-Za-z]{1,2}[^A-Za-z0-9\s]{0,2} )?'
PLANNER_STOP = re.compile(
    r'^[^A-Za-z0-9]{0,3}(?:[A-Za-z]{1,2}[^A-Za-z0-9\s]{0,2} (?=pickup|d?ropoff))?'
    r'(pick ?-?up|d?rop ?-?off) ?'
    r'(?:[^\w\s()]{0,3}|[A-Za-z]) ?'
    r'(' + DC + r'{1,2}) ?orders?\b', re.IGNORECASE | ASCII)
PLANNER_EXPECTED = re.compile(r'\bexpected\s*by\s*' + CLOCK_TIME,
                              re.IGNORECASE | ASCII)
# THE PHONE'S EDGE IN FRONT OF A LABEL. A whole-screen read of 22 Oct took
# the cloth and the phone's bezel beside the pickup's label as "us Address"
# (and its link as "MU View details"): the label did not read, so the store
# kept its name and lost its street and town. One or two letters, a mark or
# two after them, then a space — the edge's own reading, never a word of the
# app's — may stand in front of the label word (PLANNER_EDGE_WORD).
# (PLANNER_EDGE_WORD is defined with PLANNER_STOP, above.)
PLANNER_ADDRESS = re.compile(r'^[^A-Za-z0-9]{0,3}' + PLANNER_EDGE_WORD + r'address\b',
                             re.IGNORECASE | ASCII)


# THE LABEL MISREAD. The driver's planner for a single trip, read whole-screen
# on shift (names and streets invented here, the layout and the slips the
# reading's): the dropoff's label came back "Addres", and the block had no
# label, so the stop kept its name and lost its street; the held order kept
# the card's corner as its end and GPS arrival never armed ("no house
# number"). The pickup's label on the same page read whole. So the label is
# also taken one edit from "Address" — a letter lost, added or changed:
# "Addres", "Adress", "Addreess", "Addross" — but only as a line of its own,
# nothing on it but the word and the screen's furniture at its ends. A word
# one letter off "Address" inside a line of text is not this label, and
# PLANNER_ADDRESS keeps the exact word's reach (with the scroll bar's tail,
# "Address he") as it was. planner_furniture still asks for the exact word:
# that is what its measurement counted.
def _one_edit(a, b):
    """True when `a` and `b` are one insertion, deletion or substitution
    apart (Levenshtein distance exactly 1)."""
    if a == b or abs(len(a) - len(b)) > 1:
        return False
    if len(a) > len(b):
        a, b = b, a
    i = 0
    while i < len(a) and a[i] == b[i]:
        i += 1
    return a[i + (len(a) == len(b)):] == b[i + 1:]


def _planner_label(line):
    """True when `line` is a stop's "Address" label: PLANNER_ADDRESS, or the
    word alone on its line one edit away from it (see _one_edit)."""
    if PLANNER_ADDRESS.match(line):
        return True
    word = re.sub(r'^[^A-Za-z0-9]+|[^A-Za-z0-9]+$', '', line)
    return _one_edit(word.lower(), 'address')


# THE COUNTRY AFTER THE ZIP. The owner's snap of 24 Oct: Uber's Trip Planner
# printed a pickup's door in its full form,
#
#     Address
#     800 <Name> Street Northwest, Solvane,
#     GA 90818, US
#
# (the name left out here; the layout the app's), the street type and the
# quadrant spelled out, the town on the street's line and the country after
# the ZIP. ", US" is nothing the comma-broken town line below allowed, so no
# line under the label was a town line: the stop kept its name and lost its
# street, town and ZIP, and the held order's pickup was never pinned ("no
# house number"). The country is the app's own furniture, the same on every
# address it is printed on, and says nothing about where the door is: ", US",
# " USA" or ", United States", with or without the comma, at the END of a line
# after a ZIP and nowhere else. It goes, and the line is read as it would be
# without it. Capitals as printed ("us" is a word, "US" the country).
PLANNER_COUNTRY = r'(?:\s*,?\s*(?:USA|US|United States))'
# A bare ZIP on a line of its own: the end of a town line the screen wrapped,
# "…, Tellmoor, GA" over "90752" on the rig's own picture of a planner — and
# the country after it, as above.
PLANNER_ZIP_LINE = re.compile(r'^(' + ZIP + r')(?: ?- ?' + DC + r'{4})?'
                              + PLANNER_COUNTRY + r'?$', ASCII)
# The country alone, what is left of a town line after its ZIP. See
# _planner_address: it is not the scroll bar's mark.
PLANNER_COUNTRY_TAIL = re.compile(r'^' + PLANNER_COUNTRY + r'$', ASCII)
# "Harrowen, GA", and whatever the line carries after the state. TOWN is
# find_address's own idea of a town; the state is the check, as it is there.
PLANNER_TOWN = re.compile(r'^[^A-Za-z]{0,3}(' + TOWN + r') ?, ?([A-Za-z]{2})\b ?(.*)$',
                          ASCII)
# ...and the comma misread. On the same shift's planner the dropoff's town line
# came back "<Town>. GA": the comma read as a full stop, so no line under the
# label was a town line and the town went with it. The comma can be lost
# outright too ("Harrowen GA"). Either is taken, but only in the shape a town
# line has and other lines under a label do not: every word of the town
# capitalised, the state two CAPITALS, and the line opening on the town's
# letter — never on a digit, so "28 Oak St NE" (a short house number inside
# the three glyphs of furniture PLANNER_TOWN allows) is not a town. "NE" is
# refused here as well: it is the only quadrant that is also a state, and a
# street whose number the reader lost ("Quillon St NE") is otherwise a town
# called "Quillon St" in Nebraska, on a driver who works Georgia.
# A full stop inside the town is taken only after a word ("St. Marys"), so the
# one in front of the state is the separator's to take and no word's.
# The shape is loose, and only the label makes it safe: on the 12 Oct journal's
# 12,229 texts, 70 lines anywhere on the screen match it (a pizza shop's "NY",
# "East Grove PA", OCR noise like "We KS") and do not match PLANNER_TOWN; none
# sits under an "Address" label, and no find_planner answer there, nor on the
# shared corpus, changed with it.
PLANNER_TOWN_LOOSE = re.compile(
    r'^[^A-Za-z0-9]{0,3}([A-Z][A-Za-z\'’-]*(?:\.?\s+[A-Z][A-Za-z\'’-]*){0,3})'
    r'(?: ?\. ?| )([A-Z]{2})\b ?(.*)$', ASCII)
PLANNER_ZIP = re.compile(r'(' + ZIP + r')(?: ?- ?' + DC + r'{4})?(?![0-9A-Za-z])', ASCII)
# A line's own furniture, off both ends: the stop's icon read as "©" in front
# of the name, a chevron or a stray mark after it. A full stop is kept at the
# end, because "Pat Q." is how the app writes a name.
PLANNER_EDGE = re.compile(r'^[^A-Za-z0-9]+|[^A-Za-z0-9.]+$', ASCII)
# One letter standing after the street's suffix: where a quadrant goes, and
# where the screen's edge leaves a mark. See _planner_address.
PLANNER_LONE_LETTER = re.compile(r'\b(?:' + STREET_SUFFIX + r')\.? ([A-Za-z])$',
                                 re.IGNORECASE | ASCII)
# ...and one letter standing after the street's two-letter QUADRANT, which is
# where nothing of a street's can stand: the 17 Oct planner read "<n> S <Name>
# Dr Sw a" for "<n> S <Name> Dr SW" (the number and name left out here, the
# slip the reading's). See _planner_address.
PLANNER_QUADRANT_LETTER = re.compile(r'\S (?:NW|NE|SW|SE) ([A-Za-z])$', re.IGNORECASE | ASCII)
# "Pl" read as "P" or "PI" at the end of the street: the 16 Oct planner's
# dropoff, "<number> <Name> Pl" on the phone, came out "<Name> P" on one
# frame and "<Name> PI" on the next, and the NucBox
# found no door for either, so GPS arrival never armed. No street type is
# "P" or "PI"; the word before it must not be one, or "Oak St P" would gain
# a second. Case kept: "Pi" or "p" is not read as this.
PLANNER_PL_SLIP = re.compile(r' (?:P|PI|P1|P\|)$', ASCII)
# A UNIT after the street: the owner's planner of 21 Oct, 13:57, printed the
# store's door as "1985 <Name> Parkway NW, STE 120" over "Tellmoor, GA 90752"
# (the name left out here), and STREET — words to the end of the line, no
# comma — took nothing, so the pickup kept its town and no street. The unit
# goes and the street stands: ", STE 120", ", Suite 120", ", Ste. 120",
# ", Unit 4", ", Apt 2B" — the word after a comma only, so a street NAMED
# "Suite" or "Unit" is never cut — or "#120" with or without the comma. The
# unit itself is a number, a number with a letter on either side, or one
# letter; nothing longer. The NucBox has no door for a suite, so it is not
# kept: the street is what is searched.
#
# ...and, from the owner's batch of 23 Oct, two more ways the app writes it:
# "3753 <Name> Hwy Suite 110" (Suite or Ste with no comma before it; a street
# is never NAMED Suite after its type) and "130 <Name> Pkwy, 140" (the unit a
# bare number after a comma, which no street ends with).
PLANNER_UNIT = re.compile(
    r'(?:\s*,\s*(?:ste|suite|unit|apt)\b\.?\s*#?|\s+(?:ste|suite)\b\.?\s*#?|\s*,?\s*#'
    r'|\s*,\s*(?=\d{1,5}$))\s*'
    r'(?:[A-Za-z]?\d{1,5}[A-Za-z]?|[A-Za-z])$', re.IGNORECASE | ASCII)


# THE PHONE'S EDGE AFTER A STREET. The same 22 Oct read gave the dropoff's
# street as "\ <n> <Name> Dr NW > i": the cloth beside the phone read as a
# chevron and a letter. STREET wants words to the end of the line, so the
# stop kept its town and lost its street, and the order kept the card's
# corner. A mark no street prints (anything but a letter, a digit, a space
# and . , ' # & / ( ) -) standing after a space, with nothing after it that
# holds three letters in a row, is the edge's: the line ends before it.
PLANNER_EDGE_MARK = re.compile(r"\s+[^A-Za-z0-9\s.,'#&/()\-]", ASCII)


# "Dr" read as "Or" in the street's type: the 22 Oct card-box read of the
# planner gave "<n> <Name> Or NW" where the whole read of the same screen
# gave "<n> <Name> Dr NW", and streets.js's index refuses the slip (one the
# reader makes the same way in every frame cannot be told from a real
# street there: "Cedar Ridge Or" and "Pettle Or NE" on the week's cards). No
# street type is "Or". Only as the last word, or the last before a quadrant,
# after a name that is not itself a type; case kept, so "OR" and "or" are
# not taken.
PLANNER_OR_SLIP = re.compile(r' Or(?=(?: (?:NW|NE|SW|SE|N|S|E|W))?$)', ASCII)


def _planner_or_slip(street):
    """`street` with "Or" read for "Dr" in the type's place: see above."""
    m = PLANNER_OR_SLIP.search(street)
    if not m:
        return street
    before = street[:m.start()].split(' ')
    if len(before) < 2 or not re.fullmatch(r'[A-Za-z]{2,}', before[-1]) \
            or re.fullmatch(STREET_SUFFIX, before[-1], re.IGNORECASE):
        return street
    return street[:m.start()] + ' Dr' + street[m.end():]


# THE QUADRANT'S "W" READ AS ITS LOOK-ALIKES. The owner's snap of 30 Oct,
# 20:21: the held order's door off the Trip Planner was "<n> <Name> Brook Way
# NUP, <Town>" — the planner's "NW" with its W read as "UP" — and the server's
# search refused it ("not inside the card's reach"); a later read of the same
# stop gave "NW". A wide W is what this reader splits: "UP", "VV", "IW", a
# space inside it ("N W"), or a period after it ("NW."). A CLOSED list, and
# only for the north- and south-WEST quadrants (the slips are all of the W),
# only as the LAST word of a street (end of the street, or before its
# corner's "&" or its town's comma), and only after a word: no street name is
# "NUP" or "SVV", and nowhere else is a quadrant read. "N W" and "S W" also
# want a street type in front: after a bare name a lone "N" or "S" may be
# part of it. Not before a suite's comma ("Dorvan Hwy SW., Suite 200" is
# the abbreviation's period, inside a store's bracket). MEASURED over every text on file (meas1022's journals
# and the shared corpus, 31 Oct): see AUDITS.md, the quadrant-slip entry.
# The JavaScript twin is QUADRANT_SLIP in offer-parser.js.
QUADRANT_SLIP = re.compile(
    r'(?<=[A-Za-z.] )(?:([NS])(?:UP|VV|IW)|([NS]) W|([NS])W\.)(?=\s*(?:$|[,&\n]))'
    r'(?!\s*,\s*(?:[Ss]uite|[Ss]te|[Uu]nit|[Aa]pt)\b)', ASCII)


def quadrant_slip(text):
    """`text` with a slip of a street's trailing NW/SW quadrant mended: see
    QUADRANT_SLIP. Anything not a string is passed back."""
    if not isinstance(text, str) or not text:
        return text

    def mend(m):
        if m.group(2):
            # ONE dot off the type, as the twin's /\.$/ takes (review of 6 Nov:
            # rstrip('.') took every dot, so "Dr.. S W" was "SW" here and "S W"
            # in offer-parser.js). Every other type test in both ports allows
            # one dot (DOOR_TYPE, LABEL_TYPE): a type with two marks after it is
            # not known to be a type, and the slip is left as read.
            before = text[:m.start()].split()
            if not before or not re.fullmatch(STREET_SUFFIX, re.sub(r'\.$', '', before[-1]),
                                              re.IGNORECASE):
                return m.group(0)
        return (m.group(1) or m.group(2) or m.group(3)) + 'W'
    return QUADRANT_SLIP.sub(mend, text)


# THE PHONE'S EDGE IN FRONT OF THE HOUSE NUMBER. The owner's planner read of
# 28 Oct, 17:48, gave both dropoffs' streets as "Te <n> <Name> Rd NW" and
# "ie <n> <Name> Ln" (the numbers and names left out here): the edge and the
# stop's icon beside the street line read as letters, STREET wants the house
# number first, and both stops kept their town and lost their street. The
# edge word is the labels' (PLANNER_EDGE_WORD): one or two letters and a mark
# or two, then a space; here it must be followed by a house number — digits
# and a space then a letter — which a street line opens with and no word of
# a street's does. Only on a line the planner grammar has already taken for
# the street line under an "Address" label (_planner_address,
# _planner_address_lines); never anywhere else on the screen.
PLANNER_EDGE_HOUSE = re.compile(
    r'^([^A-Za-z0-9]{0,3})[A-Za-z]{1,2}[^A-Za-z0-9\s]{0,2} (?=\d{1,6} [A-Za-z])', ASCII)


def _planner_edge_house(line):
    """`line` less the edge's word in front of its house number: see
    PLANNER_EDGE_HOUSE. Unchanged when no house number follows."""
    return PLANNER_EDGE_HOUSE.sub(r'\1', line or '', count=1)


def _planner_edge_cut(line):
    """`line` less the edge's mark and what follows it: see PLANNER_EDGE_MARK.
    Unchanged when what follows the mark holds a word."""
    for m in PLANNER_EDGE_MARK.finditer(line):
        if m.start() and not re.search(r'[A-Za-z]{3}', line[m.start():]):
            return line[:m.start()]
    return line


def _planner_pl_slip(street):
    """`street` with a final "P"/"PI" read for "Pl", when the word before it
    is a name and not itself a street type. See PLANNER_PL_SLIP."""
    m = PLANNER_PL_SLIP.search(street)
    if not m:
        return street
    before = street[:m.start()].split(' ')
    if len(before) < 2 or not re.fullmatch(r'[A-Za-z]{2,}', before[-1]) \
            or re.fullmatch(STREET_SUFFIX, before[-1], re.IGNORECASE):
        return street
    return street[:m.start()] + ' Pl'


def _planner_label_tail(label_line):
    """True when the stop's "Address" label carries something after the word
    ("Address he", "Address E"): the scroll bar's mark, nothing the app prints
    there. A label taken one edit from the word (_planner_label) is the word
    alone on its line, so it carries none."""
    m = PLANNER_ADDRESS.match(label_line or '')
    return bool(m and label_line[m.end():].strip())


def _planner_address(street_line, town_line, label_line=None):
    """The street and the town under a stop's "Address" label, field by field.

    A field that does not read is None and the others stand: a town line whose
    state is not a state takes the town with it, and leaves the street.

    THE LETTER AFTER THE STREET. The rig's own reading of a planner was

        Address he
        4821 Kestrel Dr S
        Harrowen, GA E

    and the street on the phone was "<number> <name> Dr", nothing after it. The
    three tails are the screen's scroll bar, which sits at the right edge
    beside exactly those three lines: "he" after a label, "E" after a state,
    where nothing real can stand, and "S" after the street's suffix — where a
    quadrant CAN stand. Of the 1,802 distinct places in the owner's week, 508
    follow a suffix with NW, NE, SW or SE, and 7 with a single N, S, E or W
    that is real: Vosk Pkwy N and S, Wicketts Forge Dr E and W, roads this
    driver works on. So a single letter there is real sometimes and junk
    sometimes, and the word alone cannot say which.

    The line under it can. The bar is a column, and a column marks every line
    it passes: when the town line carries something after its state that is not
    a ZIP — which no town line has a use for — the street line beside it is in
    the same column and its lone letter is taken as the same mark. With a clean
    town line it is kept, as the quadrant it may be. Two letters are never
    touched: that is NW/NE/SW/SE, and "Ct", which is a street.

    AFTER THE QUADRANT. The 17 Oct planner's dropoff read

        Address E
        7 cy ee
        <n> S <Name> Dr Sw a
        Harrowen, GA

    (the number and name left out; the layout and the slips the reading's):
    the bar again, beside the label ("E") and the street ("a"), with the town
    line clean this time. After a two-letter quadrant (PLANNER_QUADRANT_LETTER)
    a lone letter is no quadrant and no part of the street, so the evidence it
    needs is weaker: the column's mark on EITHER line it passes, the town line
    as above or the label (_planner_label_tail). After a suffix it still needs
    the town line's, because there the letter may be the real quadrant and the
    label sits further up the column, a stop's name and a place between. A
    lone letter after a quadrant with both lines clean is kept: a unit's
    letter can stand there, and nothing on the screen says otherwise. On the
    shared corpus no planner street ended in a quadrant and a lone letter
    before this case; the sheet's "412 Wrenfield Dr NW P &" is read by
    sheet_dropoff, which ends the street at its suffix and quadrant anyway.
    """
    city = state = zipcode = None
    tail = False
    t = _planner_town(town_line)
    if t:
        town = CITY_JUNK.sub('', re.sub(r'\s+', ' ', t.group(1)).strip(' .,'))
        if len(town) >= 3:
            city, state = town, t.group(2).upper()
            rest = t.group(3).strip()
            z = PLANNER_ZIP.match(rest)
            zipcode = a_zip(z.group(1)) if z else None
            after = (rest[z.end():] if zipcode else rest).strip()
            # The country after a ZIP (PLANNER_COUNTRY_TAIL; the owner's snap
            # of 24 Oct, "GA 90818, US") is the app's, not the scroll bar's:
            # read as a mark, it would take a real quadrant "S" or "N" off the
            # street beside it.
            if zipcode and PLANNER_COUNTRY_TAIL.match(after):
                after = ''
            tail = bool(after)
    street = PLANNER_UNIT.sub('', PLANNER_EDGE.sub('', _planner_edge_cut(
        _planner_edge_house(street_line))))
    lone = PLANNER_LONE_LETTER.search(street)
    if lone and tail:
        street = street[:lone.start(1)].rstrip()
    quad = PLANNER_QUADRANT_LETTER.search(street)
    if quad and (tail or _planner_label_tail(label_line)):
        street = street[:quad.start(1)].rstrip()
    s = STREET.match(street)
    street = re.sub(r'\s+', ' ', s.group(1)).strip(' .,') if s else None
    if street:
        street = quadrant_slip(_planner_or_slip(_planner_pl_slip(street)))
    # What to show and to store. The state goes in only beside a ZIP, which
    # is find_address's line exactly; without one, "…, Harrowen, GA" would end
    # on a word Advice.area cannot take for a town, and the geography would go
    # silent on the very address this was read for. `state` is still returned.
    parts = [p for p in (street, city) if p]
    if zipcode:
        parts.append('%s %s' % (state, zipcode))
    return {'street': street, 'city': city, 'state': state, 'zip': zipcode,
            'line': ', '.join(parts) or None}


def _planner_town(line):
    """`line` as a town line — "Town, ST" and whatever follows the state — when
    it is one whose state is a state, else None. The comma may be a full stop
    or missing, in the narrower shape PLANNER_TOWN_LOOSE allows."""
    t = PLANNER_TOWN.match(line or '')
    if t and t.group(2).upper() in STATES:
        return t
    t = PLANNER_TOWN_LOOSE.match(line or '')
    return t if t and t.group(2) in STATES and t.group(2) != 'NE' else None


# A quadrant the screen wrapped off the end of the street onto the town line:
#
#     4410 Fable W Lantern Parkway         the street, then its quadrant
#     Northwest, Harrowen, GA 90660        heading the town line
#
# on the driver's Trip Planner for a restaurant pickup (the street invented,
# the layout as read). The town line then opens with "Northwest" and TOWN
# cannot take "Northwest, Harrowen" for a town, so no line under the label was
# a town line: the stop kept a bare street and no town or ZIP, and the map had
# nothing to search it with but the street. The quadrant is the street's, and
# goes back on the end of it; the rest of the line is read as the town line it
# is. Spelled out or as the two letters, and the four single words too.
PLANNER_QUADRANT_LEAD = re.compile(
    r'^[^A-Za-z0-9]{0,3}((?:north|south) ?(?:east|west)|north|south|east|west'
    r'|[NS][EW]) ?, ?(.+)$', re.IGNORECASE | ASCII)

# The state and the ZIP alone on a line — the end of a town line the screen
# broke after the town's comma — and the country after them or none
# (PLANNER_COUNTRY). See _planner_address_lines.
PLANNER_STATE_ZIP_LINE = re.compile(
    r'^[A-Z]{2}\s+' + ZIP + r'(?:\s*-\s*\d{4})?' + PLANNER_COUNTRY + r'?$', ASCII)
# A street line that ends in its town: a house number first, then the last
# comma, or full stop with a space in front of it, before a town (TOWN, as
# find_address takes one) that ends the line. See _planner_address_lines.
PLANNER_STREET_TOWN = re.compile(
    r'^(\W{0,3}' + DC + r'{1,6} .*\S)(?:\s*,\s*|\s+\.\s*)(' + TOWN + r')$', ASCII)


def _planner_trim(line):
    """`line` less the spaces and commas that end it: any whitespace, as the
    JavaScript twin's /[\\s,]+$/ (review, 27 Oct: rstrip(' ,') left a tab
    or a no-break space the other kept)."""
    return re.sub(r'[\s,]+$', '', line)


def _planner_address_lines(block, label):
    """The street line, the town line and the place's name under the "Address"
    label at block[label]: the first two as _planner_address takes them, each
    None when it did not read, and the place None unless the fourth layout
    (see PLANNER_HOUSE) or a line over a one-line street and town printed one.

    The app lays an address out three ways. The first is the planner this
    reader was built on; the other two are both on the photographs of a
    stacked trip, two pickups over a dropoff, that this was written from:

        4821 Kestrel Dr            street, then "Town, ST"
        Harrowen, GA
        1200 Fable Pkwy NW,        street with its comma, then town and ZIP
        Tellmoor, GA 90744
        1625 Fable Blvd NW, Tellmoor, GA     street AND town on one line, the
        90752                                ZIP wrapped onto the next

    The third was read as no address at all — measured on the photograph,
    through the read path (fit_for_ocr, to_grey, preprocess, ocr_lines): no
    line under the label was a town line, so the stop kept its name and lost
    where it was. The town is
    looked for in the two lines under the label, as before; a line that is a
    street and a town is split at the last comma whose remainder is a town
    line; and a town line with nothing after its state takes a bare ZIP on the
    line under it — the third under the label, and no further.
    """
    under = block[label + 1:label + 4]
    # A town line the screen broke after its comma: "130 <Name> Pkwy, 140,
    # Belvan," over "GA 90714-6559" (the owner's batch of 23 Oct). The first
    # line ends on a comma and the next is the state and the ZIP alone: one
    # line, so the cut below finds the town.
    #
    # ...with the country after the ZIP (PLANNER_COUNTRY; the owner's snap of
    # 24 Oct, "800 <Name> Street Northwest, Solvane," over "GA 90818, US").
    #
    # ...and the same break with the street line's separators misread: the 22
    # Oct shift's "<n> <Name> Pkwy . Tellmoor" over "GA 90744", the comma
    # before the town read as " ." and the one after it lost. When the line
    # under is the state and the ZIP alone (PLANNER_STATE_ZIP_LINE) and the
    # line over it opens with a house number and ENDS in a town after a comma
    # or a full stop with a space in front of it (PLANNER_STREET_TOWN), the two
    # are one line written as the app writes it, "<street>, <Town>, ST ZIP".
    # A full stop with no space before it is a word's ("Pkwy. Tellmoor" is the
    # abbreviation's, and the town has nothing to start at) and is not taken.
    # The "ST ZIP" line is the anchor: two capitals that must be a state and
    # five digits that must be a ZIP, alone on their line, straight under the
    # label's first line, which no other line of the app's is.
    if len(under) >= 2 and PLANNER_STATE_ZIP_LINE.match(under[1].strip()):
        st = PLANNER_STREET_TOWN.match(_planner_trim(under[0].strip()))
        if st:
            under = ['%s, %s, %s' % (st.group(1), st.group(2), under[1].strip())] + under[2:]
        elif under[0].rstrip().endswith(','):
            under = [under[0].rstrip() + ' ' + under[1].strip()] + under[2:]
    street_line = town_line = place = None
    town_at = None
    for j, l in enumerate(under[:2]):
        # The street's own quadrant, wrapped onto the town line: see
        # PLANNER_QUADRANT_LEAD. Only under a street line, and only when what
        # follows the quadrant is a town line in its own right.
        q = PLANNER_QUADRANT_LEAD.match(l) if j else None
        if q and _planner_town(q.group(2)):
            town_at, town_line = j, q.group(2)
            street_line = _planner_trim(under[0]) + ' ' + q.group(1)
            break
        if _planner_town(l):
            town_at, town_line = j, l
            street_line = under[0] if j else None
            break
        cut = _planner_cut(l)
        if cut is not None and re.match(r'\W{0,3}\d', _planner_edge_house(l)):
            town_at, street_line, town_line = j, l[:cut.start()], l[cut.end():].strip()
            # A line over a street that carries its own town is the place's
            # name: see the fourth layout, below.
            place = _planner_place(under[:j], town_line)
            break
    # ...or a line of marks between the street and the town (the owner's
    # whole read of 22 Oct: "<n> <Name> Dr NW" / "e" / "Tellmoor, GA"): the
    # cloth beside the phone read as a line of its own. The town is taken off
    # the THIRD line only when the second holds no word (no two letters in a
    # row) and the first opens with a house number.
    if town_at is None and len(under) >= 3 \
            and re.match(r'\W{0,3}\d', _planner_edge_house(under[0])) \
            and not re.search(r'[A-Za-z]{2}', under[1]) and _planner_town(under[2]):
        town_at, street_line, town_line = 2, under[0], under[2]
    if town_at is None:
        found = _planner_under_a_place(block, label)
        if found is None:
            return (under[0] if under else None), None, None
        town_at, street_line, town_line, place = found
        under = block[label + 1:]
    t = _planner_town(town_line)
    if not t.group(3).strip() and town_at + 1 < len(under) \
            and PLANNER_ZIP_LINE.match(under[town_at + 1]):
        town_line = town_line + ' ' + under[town_at + 1]
    return street_line, town_line, place


def _planner_cut(line):
    """The last comma in `line` whose remainder is a town line, or None."""
    cut = None
    for c in re.finditer(',', line):
        if _planner_town(line[c.end():].strip()):
            cut = c
    return cut


# The fourth layout, off the driver's planner for a dropoff at a hotel:
#
#     Address
#     Homez3 Stays by Fable Tellmoor NW     the place's name, with the reader's
#     Tellmoor                              noise in it; the town, bare;
#     1180 Wrenfield Rd NW, Tellmoor, GA    then the street and town, no ZIP
#     View details
#
# (the place, the number and the street invented; the layout and the noise
# the rig's own box read of it). Nothing in the two lines under the label is a
# town line, so the stop kept its name and lost where it was: street, town and
# line all None, the order's corner left as its destination, and GPS arrival
# never armed ("no house number"). The street is the line that opens with a
# house number — PLANNER_HOUSE — anywhere in the block down to "View details",
# taken with its town either on its own line (split at its last comma, as the
# third layout is) or on the line under it. What stands above it is the
# place's name, unless it is the town again. Only when the two lines under the
# label held no town line, so the three layouts above read as they did.
PLANNER_HOUSE = re.compile(r'^\W{0,3}' + DC + r'{1,6} [A-Za-z]', ASCII)
PLANNER_DETAILS = re.compile(r'^[^A-Za-z0-9]{0,3}' + PLANNER_EDGE_WORD + r'view ?details\b',
                             re.IGNORECASE | ASCII)


def _planner_under_a_place(block, label):
    """(where the town line sits under the label, the street line, the town
    line, the place) for the fourth layout above, or None."""
    under = []
    for l in block[label + 1:label + 6]:
        if PLANNER_DETAILS.match(l):
            break
        under.append(l)
    for j, l in enumerate(under):
        if not PLANNER_HOUSE.match(l):
            continue
        cut = _planner_cut(l)
        if cut is not None:
            town_at, street_line, town_line = j, l[:cut.start()], l[cut.end():].strip()
        elif j + 1 < len(under) and _planner_town(under[j + 1]):
            town_at, street_line, town_line = j + 1, l, under[j + 1]
        else:
            continue
        return town_at, street_line, town_line, _planner_place(under[:j], town_line)
    return None


# WHAT A PLACE LOOKS LIKE. A place is searched now (server.js searchHeldPlace,
# the owner's decision of 17 Oct), so junk taken for one is a question asked of
# the NucBox in the order's name, and the 17 Oct planner put the scroll bar and
# the stop's icon on the line over the street: "7 cy ee" was its `place`. A
# place is a NAME: a word of three letters or more (PLACE_NAME_WORD), and
# letters for at least half of what is on the line that is not a space
# (looks_like_a_name). Every place in the shared corpus passes — "Larksour
# Inn & Suites Tellmoor NW", "Fable Parking Dec", "Fable Internationa",
# "1200 Fable Tower" — and "7 cy ee" (no word of three) does not, nor would a
# row of marks with one short word in it. Both readers' places, the planner's
# (_planner_place) and the customer sheet's (_sheet_place), by this one rule.
PLACE_NAME_WORD = re.compile(r'[A-Za-z]{3}', ASCII)


def looks_like_a_name(name):
    """True when `name` is shaped like a place's name: see PLACE_NAME_WORD."""
    if not name or not PLACE_NAME_WORD.search(name):
        return False
    letters = len(re.findall(r'[A-Za-z]', name))
    return letters * 2 >= len(re.sub(r'\s', '', name))


def _planner_place(lines, town_line):
    """The place's name among `lines`, the ones over a stop's street: the first
    shaped like a name (looks_like_a_name) that is not the town said again on
    its own."""
    town = _planner_town(town_line).group(1).strip().lower()
    for l in lines:
        name = PLANNER_EDGE.sub('', l)
        if looks_like_a_name(name) and name.lower() != town:
            return name
    return None


# The app's bar under the list, "Stop New Requests" beside its two icons, on
# every read of a planner on file. It is where the list ENDS: a stop whose
# header is the last thing above it — a dropoff scrolled down to its header, on
# the photograph of a stacked trip — had the bar read as its name.
PLANNER_BAR = re.compile(r'^[^A-Za-z0-9]{0,3}stop new requests\b', re.IGNORECASE | ASCII)


def _planner_lines(text):
    """The text's lines, each normalize()d on its own and the empty ones gone,
    and where the stop headers among them are. One split for find_planner and
    planner_bounded, so the two can never disagree about which line is a stop.
    Nothing from the app's bar down: see PLANNER_BAR."""
    lines = [normalize(l) for l in re.split(r'[\r\n]+', str(text or ''))]
    lines = [l for l in lines if l]
    bar = next((i for i, l in enumerate(lines) if PLANNER_BAR.match(l)), None)
    if bar is not None:
        lines = lines[:bar]
    return lines, [i for i, l in enumerate(lines) if PLANNER_STOP.match(l)]


def find_planner(text):
    """The stops on Uber's Trip Planner, in the order the screen lists them.

    A list of {'kind': 'pickup'|'dropoff', 'orders', 'name', 'expectedBy',
    'street', 'city', 'state', 'zip', 'line', 'place'}, or None when the text
    carries no stop header and is not a headless page (below). `expectedBy` is
    minutes since midnight, through time_of_day.
    Every field that does not read is None and is never guessed; a closed block
    has no address and says so with five Nones.

    Line by line, because the planner's grammar IS its lines: which line
    follows the header is the name, which two follow the label are the address.
    normalize() is applied to each line on its own, as line_starts does.

    THE PAGE'S TWO EDGES, which a stop can be cut by, each said on the stop
    as `partial` and on no other stop — the key is absent from a stop the page
    shows from its header down:

      * 'top': a page that starts mid-stop, an "Address" block with no header
        above it (see _planner_orphan). Kept as a stop of kind None: the
        header that said pickup or dropoff is above the glass, so nothing says
        which, and it is never guessed.
      * 'bottom': the last header with no address under it and no "Waybill"
        after it — a block cut by the foot of the page, as against a closed
        one, which the list's end under it shows is closed.

    Neither is ever a destination. The scanner's planner line is handed the
    headed stops only, without the key, exactly as before; a sighting carries
    all of them, and the assembler (assemble.js) counts only the headed ones
    when it decides an end. See planner_stops in scan_pi.py.

    A HEADLESS PAGE — no stop header at all, an address block and "Waybill"
    under it — is the one stop of kind None, `partial: 'top'`, and nothing
    else (see _planner_headless). It is the foot of a list whose last header
    the page above cut: a lone dropoff scrolled so that its header and its
    address fall on two pages. Read as None, the address was lost, and the
    stitch in assemble.js could join the two pages only when the lower one
    also showed a header.
    """
    if _customer_sheet(text):
        return None
    lines, heads = _planner_lines(text)
    if not heads:
        headless = _planner_headless(lines)
        # ...or, the foot the bar alone, the trip's last block in the shape
        # planner_foot names (the owner's read of 21 Oct, 15:00).
        if headless is None and planner_foot(text):
            headless = _planner_orphan(lines, len(lines))
        return [headless] if headless is not None else None
    stops = []
    top = _planner_orphan(lines, heads[0])
    if top is not None:
        stops.append(top)
    for k, at in enumerate(heads):
        head = PLANNER_STOP.match(lines[at])
        block = lines[at + 1:heads[k + 1] if k + 1 < len(heads) else len(lines)]
        count = to_number(head.group(2))
        # The name is the line under the header, when that line is not the
        # time or the label — a reader that lost the name must not promote
        # whatever came next into it. Two letters in a row, or it is a mark.
        name = None
        if block and not PLANNER_EXPECTED.search(block[0]) \
                and not _planner_label(block[0]):
            name = _planner_name(block[0])
        due = None
        for line in block:
            m = PLANNER_EXPECTED.search(line)
            if m:
                due = time_of_day(m.group(1), m.group(2), m.group(3))
                break
        # Under the label, the street and then the town. The town line is
        # looked for in the two lines after the label, so a street the reader
        # lost does not push the town out of reach — and a line that IS the
        # town is never read as a street. See _planner_address_lines.
        #
        # ONLY THIS STOP'S LABEL. A block runs to the next header the reader
        # found, and a header it lost puts the next stop's lines in this one —
        # its name, its time, its address. The second "Expected by" in a block
        # is where that next stop began, so the label is looked for above it:
        # a dropoff whose own address is scrolled off, or closed, is recorded
        # with none, and never with the pickup's under it.
        street_line = town_line = place = None
        times = [j for j, l in enumerate(block) if PLANNER_EXPECTED.search(l)]
        own = block[:times[1]] if len(times) > 1 else block
        label = next((j for j, l in enumerate(own) if _planner_label(l)), None)
        if label is not None:
            street_line, town_line, place = _planner_address_lines(own, label)
        stop = {'kind': 'pickup' if head.group(1)[0] in 'pP' else 'dropoff',
                'orders': int(count) if count is not None and count >= 1
                and count == int(count) else None,
                'name': name, 'expectedBy': due}
        stop.update(_planner_address(street_line, town_line,
                                     own[label] if label is not None else None))
        # The hotel or business the address is at, when the block names one:
        # never the street, and searched only for a held order's end whose door
        # the NucBox lacks (server.js searchHeldPlace; the owner, 17 Oct). See
        # PLANNER_HOUSE.
        stop['place'] = place
        stops.append(stop)
    lost = _planner_lost_dropoff(lines, heads) if top is None else None
    if lost is not None:
        stops.append(lost)
    last = stops[-1]
    if not (last['street'] or last['city']) \
            and not any(PLANNER_END.match(l) for l in lines[heads[-1] + 1:]):
        last['partial'] = 'bottom'
    return stops


# THE STOP'S ICON, read as letters in front of its name. The planner draws a
# round icon beside each stop's name; the reader turns it into "©", which
# PLANNER_EDGE takes off, or into the letter o: "oO Outback Steakhouse" and
# "o <Customer> J" on the owner's read of 20 Oct, 21:08 (the customer's name
# left out here), and the panel showed the store as "oO Outback Steakhouse".
# So a first word made only of one or two o's, in either case, goes too — but
# only with two letters in a row left after it, so a name that IS "Oo" is not
# emptied. No name the planner prints opens with a word of o's alone:
# "O'Charley's" keeps its apostrophe and is one word.
PLANNER_ICON = re.compile(r'^[oO]{1,2}\s+(?=.*[A-Za-z]{2})', ASCII)


def _planner_name(line):
    """A stop's name as the line under its header printed it, its edge
    furniture (PLANNER_EDGE) and its icon (PLANNER_ICON) taken off; None
    without two letters in a row, which is a mark and not a name."""
    name = PLANNER_EDGE.sub('', PLANNER_ICON.sub('', PLANNER_EDGE.sub('', line or '')))
    return name if re.search(r'[A-Za-z]{2}', name) else None


# THE DROPOFF WHOSE HEADER THE READER LOST, on a single trip's planner. The
# owner's read of 20 Oct, 21:08, one Uber order held (names and streets
# invented here, the layout and the slips the reading's):
#
#     Pickup · 1 order             the one header that read
#     oO Fable Steakhouse
#     Expected by 9:05 PM
#     Address
#     810 Ardley West Corwin Parkway,
#     Tellmoor, GA 90744
#     View details                 the pickup's block, closed by its link
#     o Pat J                      ...and the next stop's, its header lost
#     Expected by 9:34 PM
#     Address
#     2400 Tansy Creek Blvd
#     Harrowen, GA
#     View details
#
# "Dropoff · 1 order" went to OCR, so the dropoff's lines fell into the
# pickup's block, find_planner made no dropoff, and the hold kept the card's
# own end, a street with no house number. The block's second "Expected by"
# already said a header was lost (planner_ends: unbounded) and kept the
# pickup from taking the dropoff's address. What is new is that the lost stop
# is kept as the dropoff — `partial: 'header'` — in exactly this shape, all of:
#
#   - the page's ONLY header is a Pickup of "1 order", with no stop above it
#     (no orphan address block): one order picked up is one dropped off, and
#     on a single trip the stop after its one pickup is that dropoff;
#   - that header's block holds exactly two "Expected by" lines — one header
#     lost, not two;
#   - the pickup's own block above the second is OPEN and closed: its own
#     "Address" label, and "View details" on the line straight above the lost
#     stop's name — so the lines that follow are a new block by the screen's
#     own layout, not the pickup's tail;
#   - that name is a name (two letters in a row, not a label or a time), and
#     under the second time an "Address" label with a street that opens with
#     a house number and a town both read.
#
# Its count is None: the header that said it is the line that was lost. It is
# never bounded (planner_ends), so plannerDestination never files it, nor the
# lone-dropoff rule, which wants "1 order"; the assembler files it only on the
# held card's own witness, the card's end naming this street (assemble.js,
# lostHeaderDropoff; with two orders held, the cardStreet cue it is already
# asked). It is not on the planner line (planner_stops). Measured before it
# went in, over the shared corpus's 519 distinct texts (cases.json and
# sequences.json): it adds a stop to none but the cases written for it. The
# single trip whose pickup is closed ("...the pickup keeps no address of the
# customer's") is unchanged: no "View details" stands over the lost name.
def _planner_lost_dropoff(lines, heads):
    """The dropoff a single trip's planner lost the header of, as a stop with
    `partial: 'header'`, or None: see above."""
    if len(heads) != 1:
        return None
    head = PLANNER_STOP.match(lines[heads[0]])
    if head.group(1)[0] not in 'pP' or to_number(head.group(2)) != 1:
        return None
    block = lines[heads[0] + 1:]
    times = [j for j, l in enumerate(block) if PLANNER_EXPECTED.search(l)]
    if len(times) != 2 or times[1] < 2:
        return None
    t = times[1]
    if not PLANNER_DETAILS.match(block[t - 2]) \
            or not any(_planner_label(l) for l in block[:t - 2]):
        return None
    if _planner_label(block[t - 1]) or PLANNER_DETAILS.match(block[t - 1]):
        return None
    name = _planner_name(block[t - 1])
    rest = block[t:]
    label = next((j for j, l in enumerate(rest) if _planner_label(l)), None)
    if name is None or label is None:
        return None
    street_line, town_line, place = _planner_address_lines(rest, label)
    m = PLANNER_EXPECTED.search(block[t])
    stop = {'kind': 'dropoff', 'orders': None, 'name': name,
            'expectedBy': time_of_day(m.group(1), m.group(2), m.group(3))}
    stop.update(_planner_address(street_line, town_line, rest[label]))
    if not (stop['street'] and stop['city'] and re.match(r'\d', stop['street'])):
        return None
    stop['place'] = place
    stop['partial'] = 'header'
    return stop


# UBER'S CUSTOMER SHEET IS NOT THE PLANNER, though it prints a stop header.
# The sheet pulled all the way up (see sheet_dropoff) lists the order under
# "Drop off 1 order", and PLANNER_STOP reads that as a Dropoff header: on the
# 17 Oct shift a ⌖ press over it answered with a planner of one dropoff, its
# time and no address (the order code "4K217" under it taken for the
# customer), the press's window closed on that, and the address the sheet
# printed above was never taken. So a page is no planner when it carries the
# customer sheet's own labels — "Dropoff type" or "Business / Building name"
# (SHEET_TYPE, SHEET_BUSINESS) — and none of the planner's: no title, no
# "Address" label, no "View details", no "Waybill", no "Stop New Requests"
# bar, and no Pickup header (the sheet lists only the orders it drops). One
# planner line is enough to keep the planner read as it was. Measured before
# it went in, over the shared corpus's 545 texts and the rig's journal through
# 17 Oct (12,789): it changes find_planner's answer on 2, both that shift's
# customer sheet (AUDITS.md, "Uber's customer sheet was read as a planner").
def _customer_sheet(text):
    """True when `text` is Uber's customer sheet and not the Trip Planner, by
    the labels each prints: see above."""
    lines = [normalize(l) for l in re.split(r'[\r\n]+', str(text or ''))]
    lines = [l for l in lines if l]
    if not any(SHEET_TYPE.search(l) or SHEET_BUSINESS.match(l) for l in lines):
        return False
    for l in lines:
        if PLANNER_TITLE.match(l) or _planner_label(l) or PLANNER_DETAILS.match(l) \
                or PLANNER_END.match(l) or PLANNER_BAR.match(l):
            return False
        head = PLANNER_STOP.match(l)
        if head and head.group(1)[0] in 'pP':
            return False
    return True


def _planner_orphan(lines, first):
    """The stop a page begins in the middle of, or None: an "Address" label
    above the first header, with no "Trip Planner" title over it.

    Off the rig's own reads of a stacked trip's planner, with the list
    scrolled: "Address / <street>, <town>, GA / View details" over
    "Dropoff +1 order" — the first stop's header, name and time gone above the
    glass, its address still on it. Read through the same lines a headed
    stop's address is; its kind and count are None, its name too (whatever is
    over the label may be the name or the time's own tail), and its time only
    if an "Expected by" survived above the label.

    A title above the first header means the page starts at the top of the
    list, so nothing above that header is a stop. Without the label there is
    no anchor: lines with no header and no label are not read as an address
    here, as they are not anywhere in the planner's grammar.
    """
    above = lines[:first]
    if any(PLANNER_TITLE.match(l) for l in above):
        return None
    label = next((j for j, l in enumerate(above) if _planner_label(l)), None)
    if label is None:
        return None
    due = None
    for line in above[:label]:
        m = PLANNER_EXPECTED.search(line)
        if m:
            due = time_of_day(m.group(1), m.group(2), m.group(3))
    street_line, town_line, place = _planner_address_lines(above, label)
    stop = {'kind': None, 'orders': None, 'name': None, 'expectedBy': due}
    stop.update(_planner_address(street_line, town_line, above[label]))
    stop['place'] = place
    stop['partial'] = 'top'
    return stop


def _planner_headless(lines):
    """The one stop on a page with no stop header, or None: an "Address"
    label with "Waybill" under it, read as _planner_orphan reads the block
    above a first header — the lines down to "Waybill" in place of the lines
    down to the header. Kind, count and name None, `partial: 'top'`.

    Only with the address read (a street or a town): a label and the list's
    end with nothing between them say nothing about where anything is. And
    only with "Waybill" under the label, which is what says this is the foot
    of the list and not a page of some other screen that prints "Address";
    "Waybill" above the label is not this shape. The title over it is refused
    by _planner_orphan, as there: a page that starts at the top of the list
    with no header under the title has no stop on it to be the end of.
    """
    end = next((i for i, l in enumerate(lines) if PLANNER_END.match(l)), None)
    if end is None:
        return None
    # A pickup's block whose header OCR cut to the word itself is no foot of
    # the list either (PLANNER_PICKUP_WORD, at planner_foot).
    if any(PLANNER_PICKUP_WORD.match(l) for l in lines):
        return None
    stop = _planner_orphan(lines, end)
    if stop is None or not (stop['street'] or stop['city']):
        return None
    return stop


# The two ends of the list, which is what "the planner has one dropoff" needs
# and what counting the dropoffs on the SCREEN does not give.
#
# A stop that is open is a tall block. Measured on the rig's own live view of
# the planner, 1000 rows tall: the one stop's card runs from row 163 to row 471,
# 308 rows, and the list has the 695 between the rule under the title (153) and
# the rule over the bar of buttons (848), "Waybill" sitting 58 rows under the
# card. Two open stops and that link come to 686 of the 695, and a stacked trip
# of four does not fit. What is below the screen is not read, and the one
# dropoff left on the glass may be another customer's door — filed as the order
# in the car's end, `asked: true`, into the append-only journal. Scrolled the
# other way, the same is true of a stop gone off the top.
#
# So the list has to be seen whole, and the screen marks both ends of it:
#   * the start: the "Trip Planner" title, with the first stop's header
#     straight under it. A list scrolled down puts the tail of the stop above —
#     its time, its address, "View details" — between the two, and a line with
#     two letters in a row there is taken as exactly that. The title's own line
#     may carry junk after it: the list icon beside it read as "—", "=" and
#     "Set" on the rig's reads.
#   * the end: "Waybill", after the last header. It is printed outside the
#     stop's card, centred under its edge, which is where a link for the whole
#     trip goes and not where one for a stop does. That is read off where it
#     sits: the one planner photographed has one stop, so "after the LAST stop
#     and not after each" has not been seen on a stacked trip. Through the read
#     path it was lost on the whole live view, which has the phone's bezel and
#     the cloth round it, and read on all five crops of the same pixels to the
#     phone's glass, which is what the screen box is — four as "Waybill" and one
#     as "Waypbill", so one stray letter inside the word is allowed.
# Either end missing is False, and the stops are still every stop that read:
# this decides only whether one of them may be filed, see plannerDestination
# in assemble.js, which is given both ends on each page of a sighting.
PLANNER_TITLE = re.compile(r'^[^A-Za-z0-9]{0,3}trip ?planner\b', re.IGNORECASE | ASCII)
PLANNER_END = re.compile(r'^[^A-Za-z0-9]{0,3}way ?[A-Za-z]? ?bill\b', re.IGNORECASE | ASCII)


def planner_titled(text):
    """True when a line of `text` is the "Trip Planner" title, above the app's
    bar. What the scanner's unpressed planner read asks of the whole screen
    before it sends the stops: see `auto` in digest(), rpi/scan_pi.py."""
    return any(PLANNER_TITLE.match(l) for l in _planner_lines(text)[0])


# THE LAYOUT IN PLACE OF THE TITLE. On the 16 Oct shift the single trip's
# planner was read whole with its title as "ny. mS", so planner_titled said
# no, and the page that carried the order's one dropoff was never filed. The
# owner's decision (16 Oct): a whole-screen page is the Trip Planner, title or
# not, when its layout proves it — a Pickup AND a Dropoff stop header, every
# header with its own "Expected by" before the next, "View details", and the
# app's "Stop New Requests" bar under the list. It stands in for the title
# only where the title is asked of an UNPRESSED read (the automatic read, and
# the assembler's lone dropoff); it never bounds a list — planner_ends still
# wants the title for the top. Measured before it went in: of the shared
# corpus's 532 texts, 2 are laid out so, both already titled planners; of the
# 12 Oct journal's 12,229, none — its 28 planner reads are card-box crops, one
# with the bar, none with the title or with both kinds of stop. So no page
# there newly counts as a planner, and the only untitled one known is this
# shift's. That is little evidence either way about false proofs; the four
# parts asked together are what a screen other than the planner would need
# to print to pass.
def planner_laid_out(text):
    """True when `text` has the Trip Planner's layout, as above."""
    lines = [normalize(l) for l in re.split(r'[\r\n]+', str(text or ''))]
    if not any(PLANNER_BAR.match(l) for l in lines if l):
        return False
    lines, heads = _planner_lines(text)
    kinds = set()
    for k, at in enumerate(heads):
        block = lines[at + 1:heads[k + 1] if k + 1 < len(heads) else len(lines)]
        if not any(PLANNER_EXPECTED.search(l) for l in block):
            return False
        kinds.add('pickup' if PLANNER_STOP.match(lines[at]).group(1)[0] in 'pP' else 'dropoff')
    return kinds == {'pickup', 'dropoff'} and any(PLANNER_DETAILS.match(l) for l in lines)


# THE LIST FRAMED, WITH THE TITLE SCROLLED OFF. The owner's planner of 21 Oct,
# 13:57, one Uber order held, read whole-screen (names left out, the layout
# and the slips the reading's):
#
#     Pickup - 1 order             the first line of the read
#     © <Store>
#     Expected by 2:01 PM
#     Address
#     1985 <Name> Parkway NW, STE 120
#     Tellmoor, GA 90752
#     View details
#     Dropoff - 1 order
#     oO <Customer> C,
#     Expected by 2:18 PM
#     Address
#     2282 <Name>
#     Harrowen, GA
#     View details
#     oS Q
#     =o
#     Stop New Requests            the app's bar, the foot of the screen
#
# The title had scrolled off, so planner_ends gave no top, the list was
# 'list', and its one dropoff went unfiled: the held card's legs read 0, and
# the lone-dropoff rule wants 1. What the page does show is a Pickup header
# with nothing above it — no stop's tail (its time, its address, "View
# details", a name), so no stop is above it — and the foot. True when the
# first stop header of the read is a Pickup, every line above it is the title
# or furniture (no two letters in a row, the test planner_ends asks of the
# lines between the title and the first header), and the foot is on the
# screen: the "Stop New Requests" bar, or "Waybill" after the last header.
# Alone it bounds nothing (planner_ends is unchanged); the assembler asks it
# of ONE page showing one Pickup and one Dropoff of one order each, with one
# order held (assemble.js, `framed`).
#
# ...and WITH the title, over the noise of a whole-screen read. The owner's
# planner of 22 Oct, one Uber order held, its card's legs read 0: the title,
# "Pickup - 1 order", "Dropoff - 1 order" and the bar all on the glass, and
# above the title the phone's status bar and the cloth round the phone read
# as words. Those lines are not the list's — nothing of a stop is above the
# title — so with the title on the read only the lines between it and the
# first header are asked (planner_ends' own test for the top).
def planner_framed(text):
    """True when `text` shows a Pickup header at the top of the read and the
    foot of the screen: see above."""
    raw = [normalize(l) for l in re.split(r'[\r\n]+', str(text or ''))]
    lines, heads = _planner_lines(text)
    if not heads or PLANNER_STOP.match(lines[heads[0]]).group(1)[0] not in 'pP':
        return False
    titles = [i for i in range(heads[0]) if PLANNER_TITLE.match(lines[i])]
    above = lines[titles[-1] + 1:heads[0]] if titles else lines[:heads[0]]
    if any(re.search(r'[A-Za-z]{2}', l) and not PLANNER_TITLE.match(l) for l in above):
        return False
    return any(PLANNER_BAR.match(l) for l in raw if l) \
        or any(PLANNER_END.match(l) for l in lines[heads[-1] + 1:])


# THE TRIP'S LAST STOP, ITS HEADER CROPPED OFF. The owner's card-box read of
# the planner, 21 Oct, 15:00, one Uber order held (the name left out, the
# layout as read):
#
#     Address
#     3259 <Name> Oaks Dr
#     Harrowen, GA
#     View details
#     Waybill
#     ...
#     Stop New Requests
#
# The "Dropoff" header was above the crop, so the stop was of no kind and
# nothing was filed. On Uber's Trip Planner the trip ENDS on a dropoff, so
# the last stop block on the list — the one the foot sits straight under —
# is a dropoff whatever header it had. True when the read has no stop header
# at all, and its last "View details" is: the "Address" label, a street
# opening with a house number (PLANNER_HOUSE), a town line "<Town>, ST"
# (_planner_town), "View details", each straight under the one before, and
# the next line the list's foot, "Waybill" or the "Stop New Requests" bar.
# Nothing between, nothing else accepted: a block of any other shape, or
# with a header anywhere on the read, is not this (a header lost between two
# headed stops is _planner_lost_dropoff's, and asks the card). The stop is
# find_planner's headless one; the assembler (assemble.js, footDropoff) asks
# this of it, carried on the sighting as `footed`, and files it only with one
# order held, unpressed, after the Took, and not one of its pickups.
#
# ...but not a pickup's block whose header OCR cut down to its first word. The
# shape rpi/test_loop.py's "a pickup's address is never the order's
# destination" holds (invented): "Pickup / <Store> / Expected by … / Address /
# 4100 <Name> Pkwy NW, / <Town>, GA 90744 / View details / Stop New Requests"
# — PLANNER_STOP wants the count, so the line "Pickup" is no header to it, and
# at e3fcf31 this rule filed the restaurant as the trip's end. A line that is
# the word Pickup (or "Pick up", "Picking up"), alone or with a mark or two
# after it, says whose block it is: no foot.
PLANNER_PICKUP_WORD = re.compile(r'^[^A-Za-z0-9]{0,3}pick(?:ing)? ?-? ?up\b',
                                 re.IGNORECASE | ASCII)
#
# ...and the same block WITH its "Dropoff" header. The owner's card-box read
# of 22 Oct, one Uber order held, its card's legs read 0:
#
#     Dropoff - 1 order
#     <name>
#     Expected by 6:50 PM
#     Address
#     <n> <Name> Dr NW
#     <Town>, GA
#     View details
#     5 Q                          the bar's icons, over its words
#     -o
#     Stop New Requests
#
# The header is MORE of the same evidence, not less, and the rule above
# refused it for having one. So the read may carry stop headers, the last of
# them a Dropoff with the block under it one stop (one "Expected by"; two
# are a header lost) and no Pickup word in it. And the bar's icons read as
# lines of their own between "View details" and the bar's words: up to
# PLANNER_FOOT_ICONS lines, each at most four characters and no three
# letters in a row, are taken as the bar's. "Waybill" is printed straight
# under the stop's card and is still wanted straight under it.
PLANNER_FOOT_ICONS = 8


def planner_foot(text):
    """True when `text` is the trip's last stop block, its header cropped off
    or a Dropoff, with the list's foot under it: see above."""
    raw = [normalize(l) for l in re.split(r'[\r\n]+', str(text or ''))]
    raw = [l for l in raw if l]
    heads = [i for i, l in enumerate(raw) if PLANNER_STOP.match(l)]
    if heads and PLANNER_STOP.match(raw[heads[-1]]).group(1)[0] in 'pP':
        return False
    block = raw[heads[-1] + 1:] if heads else raw
    if any(PLANNER_PICKUP_WORD.match(l) for l in block):
        return False
    # A header lost ANYWHERE on the read (two "Expected by" under one header,
    # planner_ends' test) is two stops run together, maybe two customers':
    # the last door is not this rule's to file.
    for k, at in enumerate(heads or [-1]):
        under = raw[at + 1:heads[k + 1] if k + 1 < len(heads) else len(raw)]
        if sum(1 for l in under if PLANNER_EXPECTED.search(l)) > 1:
            return False
    details = [i for i, l in enumerate(block) if PLANNER_DETAILS.match(l)]
    if not details:
        return False
    d = details[-1]
    if d < 3 or d + 1 >= len(block):
        return False
    if not PLANNER_END.match(block[d + 1]):
        k = d + 1
        while k < len(block) and not PLANNER_BAR.match(block[k]) \
                and not _planner_bar_icons(block, k):
            if k - d > PLANNER_FOOT_ICONS or len(re.sub(r'\s', '', block[k])) > 4 \
                    or re.search(r'[A-Za-z]{3}', block[k]):
                return False
            k += 1
        # ...and the icons, when they are what stood for the bar, inside the
        # same reach: they are two of its lines.
        if k >= len(block) or (not PLANNER_BAR.match(block[k])
                               and k + 1 - d > PLANNER_FOOT_ICONS):
            return False
    if _planner_label(block[d - 3]) and PLANNER_HOUSE.match(block[d - 2]) \
            and _planner_town(block[d - 1]):
        return True
    # ...or a line of marks between the street and the town, as
    # _planner_address_lines takes it.
    if d >= 4 and _planner_label(block[d - 4]) and PLANNER_HOUSE.match(block[d - 3]) \
            and not re.search(r'[A-Za-z]{2}', block[d - 2]) \
            and _planner_town(block[d - 1]):
        return True
    return bool(heads) and _planner_foot_address(block, d)


# ...and, UNDER ITS DROPOFF HEADER, the address in any layout find_planner
# itself reads. The owner's card-box read of 26 Oct, 20:38, one Uber order
# held, 44 s after the Took (the name and the door left out, the layout as
# read):
#
#     ropoff +1 order              "Dropoff • 1 order", its D cut by the box
#     oO <name>
#     Expected by 9:06 PM
#     Address
#     <Place>                      the building's name, the place line
#     <n> <Name> Ave NE, Solvane, GA    street and town on one line
#     View details
#     2 Q                          the bar's icons
#     —O
#     Stop New Requests
#
# find_planner read it as the dropoff it is, door and town, and the order kept
# its card's corner: the strict shape above wants the street and the town on
# the two lines straight over "View details", and this stop printed a place
# line over a street that carries its own town (_planner_address_lines' third
# and fourth layouts). With the Dropoff header read, the header is the
# evidence of whose block it is, and the lines between "Address" and "View
# details" need only be what the planner grammar reads as a door: one to
# three of them, the street opening with a house number, a town read. The
# headless block keeps the strict shape: there, the shape is all there is.
def _planner_foot_address(block, d):
    """True when block[:d] ends in an "Address" label over one to three lines
    that _planner_address_lines reads as a street with a house number and a
    town."""
    for label in range(d - 2, max(d - 5, -1), -1):
        if _planner_label(block[label]):
            street, town, _place = _planner_address_lines(block[:d], label)
            return bool(street and town and PLANNER_HOUSE.match(street))
    return False


# THE BAR BY ITS ICONS. The owner's card-box read of 22 Oct, 18:12: the bar's
# words came back as "pe J bs a ci a ead ; i", and its icons above them as
# "o= Q" over "—o" (the search glass and the filter), the shape every read of
# the bar on file gives them ("5 Q" / "—o", "oS Q" / "=o", "S Q" / "=o"). A
# line ending in a lone Q, a mark or two and two characters at most before it,
# straight over a line of one to three marks and an o, stands for the bar.
# Measured over the 19 and 22 Oct journals' 30,771 texts: the pair is on 7,
# every one a Trip Planner screen, 4 of them with the bar's words unread.
PLANNER_ICON_Q = re.compile(r'^\W{0,2}[A-Za-z0-9]{0,2}\W{0,2}\s?Q\.?$', ASCII)
PLANNER_ICON_O = re.compile(r'^[^A-Za-z0-9]{1,3}[oO]$', ASCII)


def _planner_bar_icons(lines, k):
    """True when lines[k] and the line under it are the bar's two icons."""
    return k + 1 < len(lines) and bool(PLANNER_ICON_Q.match(lines[k])
                                       and PLANNER_ICON_O.match(lines[k + 1]))


def planner_bounded(text):
    """True when both ends of the Trip Planner's list are on the screen: the
    title with the first stop straight under it, and "Waybill" after the last.
    False otherwise, and for a text that is no planner at all. See PLANNER_END.
    """
    top, bottom = planner_ends(text)
    return top and bottom


def planner_ends(text):
    """(top, bottom): whether each end of the Trip Planner's list is on the
    screen, by planner_bounded's two tests taken one at a time — the title with
    the first stop straight under it, and "Waybill" after the last header.
    (False, False) for a text that is no planner. A sighting says the two
    apart, as its `page`; planner_bounded is both.

    A headless page (_planner_headless) shows the list's foot and not its
    head: (False, True), so a list stitched from a page with the title over
    it and this one under it is bounded, as one with a header on each is.

    A HEADER THE READER LOST: (False, False), whatever is at the two ends. A
    block holding two "Expected by" lines is two stops under one header — the
    second's header went to OCR, and with it the stop: find_planner files that
    stop's time and address under the one above (or, above its second time,
    under nobody). Both ends were on the glass and the list between them was
    not read whole, so the one dropoff left could be another customer's door:
    on a trip of two dropoffs whose first header was lost, the page read as
    bounded with ONE dropoff, the second customer's, and plannerDestination
    filed it. Invented streets, the shape in tests/fixtures/cases.json ("a
    dropoff header the reader lost …")."""
    lines, heads = _planner_lines(text)
    if not heads:
        return False, _planner_headless(lines) is not None
    for k, at in enumerate(heads):
        block = lines[at + 1:heads[k + 1] if k + 1 < len(heads) else len(lines)]
        if sum(1 for l in block if PLANNER_EXPECTED.search(l)) > 1:
            return False, False
    titles = [i for i in range(heads[0]) if PLANNER_TITLE.match(lines[i])]
    top = bool(titles) and not any(re.search(r'[A-Za-z]{2}', l)
                                   for l in lines[titles[-1] + 1:heads[0]])
    return top, any(PLANNER_END.match(l) for l in lines[heads[-1] + 1:])


# --- what screen this is ------------------------------------------------------
#
# UBER'S NAVIGATION SHEET, OPENED: the customer's name, the street with its
# house number, the town (no ZIP), and under them "Dropoff type".
#
#     Pat Q.                       the name the collapsed bar printed after
#     1572 Larkspur Dr  P  &       "Deliver to"; the street, with the sheet's
#     Marrowick, GA                icons read as letters after it; the town
#     House                        what kind of door
#     Dropoff type                 the sheet's one label, BELOW the address
#     Meet at door
#
# (Name and street invented; the layout is the 12 Oct shift's card-box reads
# of 18 opened sheets.) find_address cannot read it — no ZIP — and
# address_stop finds no label above it, so on that shift no destination came
# off it. The owner's decision, 14 Oct 2026: on this sheet, an address
# followed by "Dropoff type", with the customer's name above it, is the
# dropoff while an order is held. So the label here is "Dropoff type" read
# UPWARDS, and the rest of the block has to be the sheet's own:
#
#   - "Dropoff type" on a line; the last one on the screen is the one read;
#   - the street: the nearest line above it opening with a HOUSE NUMBER — real
#     digits, not the letters this reader turns digits into elsewhere (DC): an
#     "S" where the number was is a lost number, not the number 5 — and not
#     opening with 0, which no house number does and the shift read once off
#     a number whose first digit was lost; within SHEET_REACH lines, cut after
#     its first street suffix and quadrant, which is where the sheet's icons
#     begin;
#   - the town: after a comma on the street line ("917 Fable Rd NW,
#     Tellmoor"), or the line under it as "Town, ST", every word capitalised
#     after the icon row's stray letters are taken off: "llmoor, GA" is a town
#     cut in half and is no town;
#   - the name: one of the two lines above the street, "First L." with the
#     full stop optional, as the app writes a customer;
#   - nothing between the name and "Dropoff type" that is another address: no
#     second house-number line and no second "Town, ST" line.
# Anything else is None. A street with no suffix is None too: the cut is what
# keeps "Pp &" off the end, and a refusal costs a blank where a wrong door
# costs the map.
#
# THE CUSTOMER SHEET, the same sheet pulled all the way up (the 17 Oct shift,
# a ⌖ press over it while an order was carried; names, places and streets
# invented, the layout and the reader's marks the rig's):
#
#     8 min ©O 4.3 mi              the bar
#     Lee R.                       the customer
#     Fable Parking Deck  O &      a PLACE, the chat and phone icons beside it
#     283 Quillon St NW,           the street, its comma, wrapped
#     Pyrnel, GA                   the town, no ZIP
#     Business / Building name     a label and its value: the place again
#     Fable Parking Deck
#     Dropoff type                 the label this rule reads upwards from
#     Meet outside
#     Drop off 1 order >           the sheet's order list, which is NOT the
#     4K217                        Trip Planner's stop header whatever it
#     Fable Grill · 1 item         looks like (see _customer_sheet)
#     Expected by 12:30 AM
#
# The rules above read it as they stand once three things are allowed for:
#
#   - the PAIR: "Business / Building name" (SHEET_BUSINESS, its OCR slips
#     too) and the line under it sit between the town and "Dropoff type".
#     SHEET_REACH is counted from the label, not from "Dropoff type", so the
#     pair costs the street no reach and a value that opens with a number
#     ("1200 Fable Tower") is never taken for the street. The label is also
#     the sheet's label on its own where "Dropoff type" did not read. "Drop
#     off N order" is not one: the Trip Planner prints that header too, and a
#     page with neither label is no sheet by _customer_sheet's test either;
#   - the comma: a street line that ends in one, or in one and the icons read
#     after it ("283 Quillon St NW, O &"), has no town on it — a tail after
#     the comma with no three letters in a row is icons, not a town cut short
#     (a cut town, "llmoor", still has its three and is still refused);
#   - the name: up to SHEET_NAME_REACH lines over the street, so the place
#     line and an icon row read on a line of its own can stand between.
#
# THE PLACE ('place'), as the planner's is — shown, and searched only for a
# held order's end whose door the NucBox lacks (server.js searchHeldPlace; the
# owner, 17 Oct): the value under the label when the pair read, else the line
# between the name and the street with the icons read after it taken off
# (every trailing word of one or two characters: "Fable Parking Dec k 2 &" is
# "Fable Parking Dec", the rig's own read of it — a place that ends in such a
# word loses it, which costs a word of a label; the search's name match,
# map-view.js placeNamed, allows the one letter that read lost). None
# otherwise.
SHEET_TYPE = re.compile(r'\bdrop ?-?off ?type\b', re.IGNORECASE | ASCII)
# "Business / Building name": two words of four or more letters either side
# of the slash, then "name", the line's own and nothing after it but marks.
# Letters, not spelling: the rig's card-box reads of that line on 17 Oct were
# ") ©usiness / Building Name" and "MUOHICSS / SUNGINg name".
SHEET_BUSINESS = re.compile(
    r'^[^A-Za-z0-9]{0,3}[A-Za-z]{4,12} ?/ ?[A-Za-z]{4,12} ?name[^A-Za-z0-9]{0,3}$',
    re.IGNORECASE | ASCII)
SHEET_ICON_TAIL = re.compile(r'(?:\s+\S{1,2})+$', ASCII)
SHEET_HOUSE = re.compile(r'^\W{0,3}(\d{1,6} [A-Za-z].*)$', ASCII)
SHEET_NUMBER = re.compile(r'^[1-9]\d{0,5} ', ASCII)
SHEET_STREET_END = re.compile(
    r'\b(?:' + STREET_SUFFIX + r')\b\.?(?:\s+(?:NW|NE|SW|SE|N|S|E|W)\b)?',
    re.IGNORECASE | ASCII)
# ASCII, as every pattern the two ports share is (see the README's note on the
# corpus): without it `\W` here was Unicode's, which takes an accented letter
# for a word character, so a mark the reader turned into "é" in front of the
# name refused the sheet on the rig and the browser read it. tests/fixtures/
# cases.json `sheets` has the case; SHEET_TOWN_WORDS asks nothing the flag
# changes and carries it so that no pattern here is the odd one out.
SHEET_NAME = re.compile(r"^\W{0,3}[A-Z][A-Za-z'’-]+ [A-Z]\.?(?:\s|$)", ASCII)
SHEET_CAPS_JUNK = re.compile(r'^(?:[A-Z]{1,2}\s+)+(?=[A-Z][a-z])', ASCII)
SHEET_TOWN_WORDS = re.compile(r"^[A-Z][a-z'’.-]+(?: [A-Z][a-z'’.-]+){0,3}$", ASCII)
# How far above "Dropoff type" the street may sit, in lines. On the 12 Oct
# sheets that read a name, a street and a town it sat 2 to 7 lines above (the
# town line, "House" and the reader's marks between); 8 is that and one more,
# CHOSEN. A block that long with no other address in it is still one stop.
SHEET_REACH = 8
# How far above the street the customer's name may sit: the 12 Oct sheets had
# it straight above or one line up; the 17 Oct customer sheet puts the place
# between, and the rig's reads put the icons on the place's line. 3 is that
# and an icon row read on its own line, CHOSEN.
SHEET_NAME_REACH = 3


def _sheet_town(line):
    """(town, state, zip) off a "Town, ST" line, or None — the town every
    word capitalised once the icon row's letters are off its front."""
    t = _planner_town(line)
    if not t:
        return None
    town = CITY_JUNK.sub('', re.sub(r'\s+', ' ', t.group(1)).strip(' .,'))
    town = SHEET_CAPS_JUNK.sub('', town)
    if not SHEET_TOWN_WORDS.match(town):
        return None
    rest = t.group(3).strip()
    z = PLANNER_ZIP.match(rest)
    return town, t.group(2).upper(), (a_zip(z.group(1)) if z else None)


def _sheet_street(line):
    """(street, what follows it on the line) for a house-number line, or None
    without a street suffix to end the street at."""
    h = SHEET_HOUSE.match(line)
    if not h:
        return None
    body = h.group(1)
    if not SHEET_NUMBER.match(body):
        return None
    end = SHEET_STREET_END.search(body)
    if not end:
        return None
    return re.sub(r'\s+', ' ', body[:end.end()]).strip(' .,'), body[end.end():]


def _sheet_place(line):
    """A place's name off one line of the sheet, the icons read after it
    taken off (SHEET_ICON_TAIL) and the screen's marks off its ends; None
    unless what is left is shaped like a name (looks_like_a_name)."""
    name = PLANNER_EDGE.sub('', SHEET_ICON_TAIL.sub('', line or ''))
    return name if looks_like_a_name(name) else None


def sheet_dropoff(text):
    """The address on Uber's opened navigation sheet — {'line', 'street',
    'city', 'state', 'zip', 'place'} — or None. See the layout above."""
    lines = [normalize(l) for l in re.split(r'[\r\n]+', str(text or ''))]
    lines = [l for l in lines if l]
    types = [i for i, l in enumerate(lines) if SHEET_TYPE.search(l)]
    pairs = [i for i, l in enumerate(lines) if SHEET_BUSINESS.match(l)]
    # The label read upwards: the last "Dropoff type", or, where that did not
    # read, the last "Business / Building name".
    d = types[-1] if types else pairs[-1] if pairs else None
    if d is None:
        return None
    # ...and the business pair between it and the street, which the reach is
    # counted from: the nearest label at or above `d`, within reach of it.
    b = next((i for i in range(d, max(-1, d - 1 - SHEET_REACH), -1) if i in pairs), None)
    top = d if b is None else b
    s = next((i for i in range(top - 1, max(-1, top - 1 - SHEET_REACH), -1)
              if SHEET_HOUSE.match(lines[i])), None)
    if s is None:
        return None
    street = _sheet_street(lines[s])
    if street is None:
        return None
    street, rest = street
    town = None
    tail = re.match(r'^\s*,\s*(.+)$', rest)
    # A tail after the comma with no three letters in a row is the sheet's
    # icons, read after a street that wrapped: its town is on the next line.
    if tail and not re.search(r'[A-Za-z]{3}', tail.group(1)):
        tail = None
    if tail:
        town = _sheet_town(tail.group(1))
        if town is None:
            bare = PLANNER_EDGE.sub('', tail.group(1))
            town = (bare, None, None) if SHEET_TOWN_WORDS.match(bare) else None
        town_at = s
    elif s + 1 < top:
        town = _sheet_town(lines[s + 1])
        town_at = s + 1
    if town is None:
        return None
    # Nothing else that is an address down to "Dropoff type"...
    if any(_planner_town(l) for l in lines[town_at + 1:d]):
        return None
    # ...and the customer's name over the street, with no address between.
    n = next((i for i in range(s - 1, s - 1 - SHEET_NAME_REACH, -1)
              if i >= 0 and SHEET_NAME.match(lines[i])), None)
    if n is None or any(SHEET_HOUSE.match(l) or _planner_town(l) for l in lines[n + 1:s]):
        return None
    # The place: the pair's value, else the line between the name and street.
    place = None
    # Not the sheet's next label, nor its order list's header, where the
    # value did not read.
    if b is not None and b + 1 < len(lines) and b + 1 != d \
            and not SHEET_TYPE.search(lines[b + 1]) and not PLANNER_STOP.match(lines[b + 1]):
        place = _sheet_place(lines[b + 1])
    if place is None and n + 1 < s:
        place = _sheet_place(lines[n + 1])
    city, state, zipcode = town
    parts = [street, city] + (['%s %s' % (state, zipcode)] if zipcode else [])
    return {'line': ', '.join(parts), 'street': street, 'city': city,
            'state': state, 'zip': zipcode, 'place': place}


# UBER'S NAVIGATION BANNER, read on its own (pipeline.read_nav_banner): the
# black band at the top of the navigation screen, which prints where the leg
# ends. The owner's snaps of 12 Nov, six navigation screens (places invented
# here, the layouts and the reader's marks the rig's):
#
#     ‹ 250 ft Fable Mill Rd         the turn, the road it is onto
#     ⦿ 2716 Larkspur Ln             the customer's door: the pin read as
#     Harrowen, GA                   "9", "°" or nothing; the town, NO ZIP
#
#     Turn right
#     Fable Sushi (Fable Pkwy)       a store: its name, its street in brackets
#     4400 Fable Pkwy,              ...and its door WITH a ZIP
#     Marrowick, GA 90788
#
# Two kinds of leg, one banner, and nothing on the band says which in words.
# The layout says it, as Uber prints it everywhere this rig has read it: a
# store's door carries its ZIP and its name above it in brackets (every pickup
# on the planner reads "<Town>, GA 90667"; the three store banners did), a
# customer's door is a street and "<Town>, GA" with no ZIP (every planner
# dropoff, the opened sheet that sheet_dropoff reads, and both customer
# banners). So the banner is a dropoff only in the customer's shape, all of:
#   - one house-number street (_sheet_street, a street suffix to end it on),
#     its town on the line or under it, a capitalised "Town, ST" and no ZIP;
#   - no bracket anywhere on the band (a store's "Name (street)");
#   - no "pick up" on the band nor on the screen under it ("First pickup",
#     "Next pickup", "Pick up 1 order" on the bar and the sheet);
#   - no second house-number street on the band, the turn's "250 ft <Road>"
#     not counted (NAV_BANNER_TURN).
# Anything else is None and the screen is left as it was read. The assembler
# still refuses it as a pickup of any order in the car (heldPickup) and files
# it at the navigation's own rank (navCandidate), never over a press.
NAV_BANNER_ICON = re.compile(r'^\W{0,3}[9oO@Q]\s+(?=[1-9]\d{0,5} [A-Za-z])', ASCII)
NAV_BANNER_PICKUP = re.compile(r'\bpick ?up\b', re.IGNORECASE | ASCII)
# ...and the turn's distance, "250 ft Fable Mill Rd", which is a number and a
# street with a suffix to _sheet_street: never the door.
NAV_BANNER_TURN = re.compile(r'^\W{0,3}\d[\d.,]* ?(?:ft|mi|m|yd|km)\b', re.IGNORECASE | ASCII)


def nav_banner(banner, text=None):
    """The customer's door on Uber's navigation banner — {'line', 'street',
    'city', 'state', 'zip', 'place'}, zip and place None — or None: see
    above. `banner` is the band's own read, `text` the screen's."""
    banner = str(banner or '')
    if not banner.strip() or '(' in banner or ')' in banner \
            or NAV_BANNER_PICKUP.search(banner) or NAV_BANNER_PICKUP.search(str(text or '')):
        return None
    lines = [normalize(l) for l in re.split(r'[\r\n]+', banner)]
    lines = [NAV_BANNER_ICON.sub('', l) for l in lines if l]
    streets = [i for i, l in enumerate(lines)
               if not NAV_BANNER_TURN.match(l) and _sheet_street(l) is not None]
    if len(streets) != 1:
        return None
    s = streets[0]
    street, rest = _sheet_street(lines[s])
    tail = re.match(r'^\s*,\s*(.+)$', rest)
    if tail and re.search(r'[A-Za-z]{3}', tail.group(1)):
        town = _sheet_town(tail.group(1))
    else:
        town = _sheet_town(lines[s + 1]) if s + 1 < len(lines) else None
    if town is None or town[2] is not None:
        return None
    city, state = town[0], town[1]
    return {'line': '%s, %s' % (street, city), 'street': street, 'city': city,
            'state': state, 'zip': None, 'place': None}


# DOORDASH'S PLACE POPUP: what the phone shows when the driver taps a stop on an
# offer card BEFORE deciding (the driver, 12 Oct: "I can tap the icons of the
# customer and business to get the address"). Two layouts are on file, and
# only one of them can be read:
#
#     <q Pickup from                 the role, the popup's own label
#     Fable Stone Chinese  t         the store, the icon at its right read as
#     Cuisine                        a letter or two, the name wrapped
#     @ 840 Fable W Lantern Pkwy NW  the street, the pin icon read in front of
#     Tellmoor, GA 90744, USA        it; the town, or "GA 90744" on the street
#     Apt/Suite: 100                 line itself; a suite line sometimes
#     Directions                     the sheet's one button, BELOW the address
#
# (Names and streets invented; the layout and the OCR's marks are the journal
# copied with the 12 Oct shift: five card-box reads of this sheet, over four
# DoorDash cards, each read 2.1 to 28.5 s after its card's last row and every
# one with no payout on it — the sheet covers the bottom of the screen, which
# is where the card box sits, so the card-box read the motion gate already
# makes is the read that sees it. Over that journal's 1,237 `screen` rows,
# "Directions" is on these five and no other.)
#
# The other layout is the one the 12 Oct snaps 16-03-08 and 16-03-17 show: a
# dark pill over the MAP, above the card box, holding a street and nothing
# else — no role, no name, no button ("4069 Fable Street North..." over the
# store icon it was tapped from). Its text has never been read: the map is
# outside the card box, and no whole-screen read runs while a card is being
# screened. It carries no role cue, so it is refused here whatever reads it.
#
# So the rules, all of them the measured sheet's:
#   - "Directions" on a line; the last one on the screen is the one read;
#   - the street: the nearest line above it opening with a HOUSE NUMBER
#     (SHEET_NUMBER's real digits), behind at most the pin icon read as a
#     mark or one or two letters ("@", "Gy", "G?"), within POPUP_TAIL lines,
#     cut after its first street suffix and quadrant as the navigation
#     sheet's street is;
#   - the town: after the street on its line ("..., Town, ST ZIP" or a bare
#     "ST ZIP"), or the line under it as "Town, ST ZIP" — a state that is a
#     state, as everywhere else;
#   - the ROLE: the nearest line above the street, within POPUP_REACH, that
#     opens with the popup's own label behind at most an icon's marks.
#     "Pickup from" is the store's (measured). The customer's is INFERRED and
#     unmeasured — no customer popup has been read — so POPUP_DROPOFF names
#     the words DoorDash uses for that stop elsewhere ("Customer dropoff",
#     "Dropoff", "Deliver to") and will need its own snap before it is
#     trusted. No role line: None, whatever else reads;
#   - the store's name: the lines between the role and the street, the icon
#     at their right (a lone lowercase letter or two, or marks) taken off;
#   - nothing that is a second answer: no label of the OTHER role within
#     POPUP_REACH above the street or below it, and no second house-number
#     line between the role and "Directions".
# Refusing costs the driver a card with the address it already printed; a
# popup taken for the wrong stop costs a pin at the wrong door.
POPUP_END = re.compile(r'^[^A-Za-z]{0,3}directions\b', re.IGNORECASE | ASCII)
# An icon read in front of a line: up to three marks, then one or two letters
# and a mark ("<q", "YJ", "G?"). In front of the label a mark may be a digit
# ("4 Pickup from"); in front of the street it may not, or the number would
# be the icon's.
POPUP_ICON = r'(?:[A-Za-z]{1,2}[^A-Za-z0-9\s]?\s+)?'
POPUP_HOUSE = re.compile(r'^[^A-Za-z0-9]{0,3}' + POPUP_ICON + r'(\d{1,6} [A-Za-z].*)$',
                         ASCII)
POPUP_PICKUP = re.compile(r'^[^A-Za-z]{0,3}' + POPUP_ICON + r'pick ?-?up from\b',
                          re.IGNORECASE | ASCII)
POPUP_DROPOFF = re.compile(r'^[^A-Za-z]{0,3}' + POPUP_ICON
                           + r'(?:custom[ea]r(?: ?drop ?-?off)?|drop ?-?off'
                           r'|deliver(?:ing)? to)\b', re.IGNORECASE | ASCII)
# The space before the state is `\s*(?:,\s*)?`, which is the `\s*,?\s*` it was
# with the two runs of space no longer able to share one stretch between them:
# the same lines match, at the same places, and a long run of spaces with no
# state after it is given back once rather than split every way (n²/2, 0.12 s
# on 4,000 spaces, measured here).
POPUP_STATE_ZIP = re.compile(r'^\s*(?:,\s*)?([A-Za-z]{2})\s+(\S{5})(?![0-9A-Za-z])', ASCII)
POPUP_NAME_JUNK = re.compile(r'(?:\s+(?:[a-z]{1,2}|[^A-Za-z0-9\s]+))+$', ASCII)
# How far below the role line the street may sit, and how far above
# "Directions", in lines. Measured on the five sheets: the street 2 to 3 lines
# under "Pickup from" (the name, a wrapped name or the reader's marks between)
# and 1 to 3 above "Directions" (the town and a suite line between). 4 is that
# and one more, CHOSEN, as SHEET_REACH is.
POPUP_REACH = 4
POPUP_TAIL = 4
# ...and the screen that looks like it and is not it (the owner's snap of 31
# Oct, 19:14): DoorDash's own pickup screen for an order TAKEN, read 14.6 s
# after a DoorDash ✓ Took with the card gone —
#
#     YW Pickup from                 the same label, behind the same icon
#     <Store> *                      the store, its icon read as a mark
#     Order includes                 what the ORDER holds: a line the offer
#     f Drink                        popup never prints, its items under it
#     @ <n> <Name> W <Name> Pkwy NW  the store's door, the pin icon in front
#     <Town>, GA <zip>, USA
#     Directions
#
# The popup's five reads on file (12 Oct, cases.json `popups`) have no "Order
# includes" — the nearest is a count, "4 items", under the button — and the
# driver cannot see an order's contents before taking it. So a "Pickup from"
# with "Order includes" under it is the store of the order in the car:
# dd.pickup (dd_pickup_from), its door read by dd_pickup_door and filed as
# that order's pickup (server.js pickupSeenArrived), and NOT a place popup —
# place_popup refuses it, so it is never filed onto a card being screened.
# Until this it typed dd.placePopup, its store name came out "<Store> Order
# includes f Drink", and nothing was filed (AUDITS.md, the two-app entry's
# Open note). One read on record: the rule is that read's shape, no wider.
POPUP_ORDER = re.compile(r'^[^A-Za-z]{0,3}order ?includes\b', re.IGNORECASE | ASCII)


def place_popup(text):
    """The address on DoorDash's place popup — {'role': 'pickup'|'dropoff',
    'name', 'line', 'street', 'city', 'state', 'zip'} — or None. `name` is the
    store's for a pickup, else None. See the layout above."""
    lines = [normalize(l) for l in re.split(r'[\r\n]+', str(text or ''))]
    lines = [l for l in lines if l]
    ends = [i for i, l in enumerate(lines) if POPUP_END.match(l)]
    if not ends:
        return None
    e = ends[-1]
    s = next((i for i in range(e - 1, max(-1, e - 1 - POPUP_TAIL), -1)
              if POPUP_HOUSE.match(lines[i])), None)
    if s is None:
        return None
    street = _sheet_street(POPUP_HOUSE.match(lines[s]).group(1))
    if street is None:
        return None
    street, rest = street
    town = None
    tail = re.match(r'^\s*,\s*(.+)$', rest)
    bare = POPUP_STATE_ZIP.match(rest)
    if tail and _sheet_town(tail.group(1)):
        town = _sheet_town(tail.group(1))
    elif bare and bare.group(1).upper() in STATES and a_zip(bare.group(2)):
        town = (None, bare.group(1).upper(), a_zip(bare.group(2)))
    elif s + 1 < e:
        town = _sheet_town(lines[s + 1])
    if town is None:
        return None
    r = next((i for i in range(s - 1, max(-1, s - 1 - POPUP_REACH), -1)
              if POPUP_PICKUP.match(lines[i]) or POPUP_DROPOFF.match(lines[i])), None)
    if r is None:
        return None
    role = 'pickup' if POPUP_PICKUP.match(lines[r]) else 'dropoff'
    other = POPUP_DROPOFF if role == 'pickup' else POPUP_PICKUP
    if any(other.match(l) for l in lines[max(0, s - POPUP_REACH):e + 1]) \
            or any(POPUP_HOUSE.match(lines[i]) for i in range(r + 1, e) if i != s):
        return None
    # ...and never the taken order's pickup screen (POPUP_ORDER): its store
    # is the order in the car's, and dd_pickup_door reads it.
    if any(POPUP_ORDER.match(l) for l in lines[r + 1:e]):
        return None
    name = None
    if role == 'pickup':
        words = [POPUP_NAME_JUNK.sub('', PLANNER_EDGE.sub('', l)) for l in lines[r + 1:s]]
        name = ' '.join(w for w in words if re.search(r'[A-Za-z]{2}', w)) or None
    city, state, zipcode = town
    parts = [street] + ([city] if city else []) \
        + (['%s %s' % (state, zipcode)] if zipcode else [])
    return {'role': role, 'name': name, 'line': ', '.join(parts), 'street': street,
            'city': city, 'state': state, 'zip': zipcode}


# Stage 2 of the multi-order design: every whole-screen read and every planner
# read goes out as a SIGHTING typed by the screen it was off, and nothing files
# on it — the dropoff and planner lines still do all the filing. This is the
# typing. Collection only: no verdict, no destination and no journal row is
# decided by it, and it is kept apart from NOT_AN_OFFER below, which DOES
# decide (a screen it names gets no verdict). The two may agree; neither asks
# the other.
#
# Built from the 12 Oct shift's journal — its 1,237 `screen` rows (the
# payout-free frames read after a card) and its offer rows' texts — and the
# readings kept with that week's 📷 Snaps. Each recogniser is the app's own
# furniture, as the reader renders it:
#
#   dd.switch      DoorDash's "Switch to dash in this busier zone" / "Don't
#                  switch".
#   uber.planner   Uber's Trip Planner: a stop header (find_planner), its
#                  title, the "Address" label, "Waybill", or the bar's "Stop
#                  New Requests" — the furniture planner_furniture names,
#                  less "Expected by", which Uber's navigation bar prints too
#                  ("4 min © 0.6 mi / Expected by 8:20 PM").
#   tripRadar      Uber's Trip Radar list: its title over an offer.
#   dd.placePopup  DoorDash's place popup, opened from a stop on an offer card:
#                  place_popup reads it — a role label, an address, and
#                  "Directions" under them.
#   dd.offer       DoorDash's card: "Guaranteed (incl. tips)" over "5.0 mi +
#                  25 min" (miles BEFORE minutes), the newer "$7.39 incl. tips /
#                  2 stops (4.3 mi) · 22 min", "Customer dropoff", "Multiple
#                  dropoffs", "All orders are picked up", "Deliver by".
#   uber.addon     Uber's offer to add to the trip in progress: its leg in
#                  plus signs, "+25 min (+ 9.6 mi) total".
#   uber.offer     Uber's card: a leg "17 min (3.7 mi)" (minutes BEFORE a
#                  bracketed distance), "Includes expected tip", "Guaranteed
#                  (incl. tip)", "Exclusive", "Est. delivery", a rider's
#                  "Verified", "Avg. wait time", "Early look", "fast charger".
#   uber.pickupNav Uber's navigation to a store: "Note from business", "Pick
#                  up in store", "Pick up order".
#   uber.nav       Uber's navigation otherwise: "Deliver to <name>", "Dropoff
#                  type", "Meet at door", "Complete delivery", "Arriving soon",
#                  and the bar "6 min © 1.7 mi" (minutes, a dot, miles, no
#                  bracket).
#   dd.finding     DoorDash idle: "Finding offers", "wait for offers", "Zone
#                  offer wait", "likely to get offers".
#   uber.finding   Uber idle: "Finding trips", "You're online", and the map's
#                  Trip Radar button with no offer under it.
#   dd.delivered   DoorDash's screen AFTER a delivery is completed: "This
#   uber.delivered dash so far" over "This offer $8.95" (and Uber's "Delivery
#                  completed", a shape no file on record holds). See
#                  delivered_screen, which says what each rests on.
#   unknown        Anything else, including screens the shift shows and this
#                  list has no name for: DoorDash's "Are you sure you want to
#                  decline this offer?", and a "Pickup from <store> /
#                  Directions" that place_popup cannot read whole. Said
#                  `unknown`, not filed under the nearest name.
#
# IN THAT ORDER, first match wins, and the order is the measurement. The
# switch prompt and the planner come first because each is unmistakable and an
# offer's furniture can sit behind either. The place popup comes before the
# offers because it is drawn ON TOP of DoorDash's card, as a card is drawn on
# top of the map: a frame with both is the popup. Offers come before navigation and
# idle because an offer card lands ON TOP of both — the map round a DoorDash
# card prints "Finding offers" until the card covers it, and Uber's offer
# slides up over the navigation bar — so a frame with both is the card. Of the
# two apps' offers, DoorDash's is asked first: its "incl. tips" and miles-then-
# minutes are its own, while "Guaranteed (incl. tip" is on both and decides
# nothing alone.
SCREENS = ('uber.offer', 'uber.addon', 'uber.planner', 'uber.pickupNav',
           'uber.nav', 'uber.finding', 'uber.delivered', 'tripRadar', 'dd.offer',
           'dd.finding', 'dd.switch', 'dd.placePopup', 'dd.delivered', 'dd.pickup',
           'dd.deliver', 'unknown')
SCREEN_DD_SWITCH = re.compile(r"switch to dash|busier zone|don.?t switch",
                              re.IGNORECASE | ASCII)
SCREEN_PLANNER = re.compile(r'^[^A-Za-z0-9]{0,3}(?:trip ?planner|address|stop new requests'
                            r'|way ?[A-Za-z]? ?bill)\b', re.IGNORECASE | ASCII)
SCREEN_RADAR = re.compile(r'\btrip ?radar\b', re.IGNORECASE | ASCII)
SCREEN_DD_OFFER = re.compile(
    r'\bincl[.,]? ?tips\b|\d ?stops? ?\(|custom[ea]r[ \t\r\n]*drop'
    r'|multiple[ \t\r\n]*drop[ \t\r\n]*-?[ \t\r\n]*offs'
    r'|all orders are picked up|deliver by|\d ?mi ?[-+·•«] ?\d{1,3} ?min',
    re.IGNORECASE | ASCII)
SCREEN_ADDON = re.compile(r'\+ ?\d{1,3} ?min\w* ?\( ?\+', re.IGNORECASE | ASCII)
# ...and the add-on's other half, its PAY: "+ $9.50" over "Guaranteed (incl.
# tip)", the plus printed in front of the headline itself. Asked only of the
# figure find_pay chose (see is_addon), never of the text at large: "+$2.00
# promo", "+$0.50 included" and "+$1.00/order" are plus signs before a dollar
# too, and find_pay has already refused every one of them as the payout.
ADDON_PAY = re.compile(r'\+ ?$', ASCII)


def is_addon(text, pay, where):
    """Whether `text`, one card's words (parse()'s `mine`), is Uber's offer to
    ADD a job to the trip in progress: its leg in plus signs, "+8 min (+1.3
    mi) total" (SCREEN_ADDON, the screen type's own test), or its headline
    payout printed "+ $9.50". Either half alone, because the reader loses a
    sign as readily as it loses a digit: "+ $4.70 / © +11min( 09 mi)" kept the
    pay's plus and lost the distance's, "$5.85 ... +18 min (+ 7.2 mi)" the
    other way round. Never a DoorDash card (SCREEN_DD_OFFER, asked first as
    _screen asks it): its "+$16.00 Guaranteed Additional" is that app's own
    kind of offer, and the owner's decision of 17 Oct is about Uber's.

    `where` is find_pay's (amount, position) list; the chosen payout is the
    first of its amount, as one_card takes it.

    Measured over every text the shared corpus and the sequences hold (473
    distinct): 6 say it — the 4 the screen type already called uber.addon
    and 2 whose minutes lost their plus — and no other text moves. On the 16
    Oct shift the driver ticked two such cards while an order was in the car,
    and both replaced it (AUDITS.md, The order in the car)."""
    if pay is None or SCREEN_DD_OFFER.search(text):
        return False
    if SCREEN_ADDON.search(text):
        return True
    at = next((pos for v, pos in where if v == pay), None)
    return at is not None and bool(ADDON_PAY.search(text[max(0, at - 3):at]))
# Uber's "Exclusive" tag, as a LABEL (the owner, 15 Nov 2026: Uber Pro's
# acceptance rate counts exclusive requests only). True where the tag is read,
# "Exclusive x" or clipped to "xclusive"; 'early' where "Early look" is (Uber
# does not say whether those count, so they are kept apart); None otherwise —
# unknown, never "not exclusive": in re-reads of one evening's Uber cards 29
# of 43 carried the tag, and of the 14 without it most were ordinary cards
# whose tag sat above the crop. Never on a DoorDash card. Feeds no pay,
# minutes, miles, verdict or rate: tools/strategy.js counts requests with it.
# The JavaScript twin is exclusiveTag.
EXCLUSIVE_TAG = re.compile(r'\be?xclusive\b', re.IGNORECASE | ASCII)
EARLY_LOOK = re.compile(r'\bearly [lt]ook\b', re.IGNORECASE | ASCII)


def exclusive_tag(text):
    """True, 'early' or None for a card's text: see EXCLUSIVE_TAG."""
    if SCREEN_DD_OFFER.search(text):
        return None
    if EARLY_LOOK.search(text):
        return 'early'
    return True if EXCLUSIVE_TAG.search(text) else None


# Uber's ride product as the ride card prints it over its payout, "UberX
# Exclusive $16.05" or "Comfort $12.40", in one short name: a LABEL (the owner,
# Nov 2026: "can the offers page have an option to select uber rides
# specifically? Usually marked as uber x"). The names are the ones the
# earnings screen prints (earnings.js RIDE), so a card and the trip it paid
# file under one word. None where the card printed none — never "UberX" by
# default: a delivery card, a DoorDash card and a ride whose top line sat
# above the crop all say nothing, and nothing is guessed for them.
#
# Anchored, because half the names are ordinary words a map or a card's
# places print too ("Comfort Inn", "Green St", "Black Rd", "+$1.08 included
# for priority"). The name counts in two places only: directly before the
# payout the reader chose (the Exclusive or Early look tag and an add-on's
# plus may sit between), or opening the text with the tag after it — the
# card's top line, as exclusive_tag reads it, when the payout did not read.
# X, XL and XXL only with "Uber" in front: a lone "XL" on the map above an
# add-on card is on the corpus. Feeds no pay, minutes, miles, verdict or
# rate. The JavaScript twin is rideProduct.
PRODUCT_NAME = (r'(?<![A-Za-z])(uber ?x ?x ?l|uber ?x ?l|uber ?x ?share|uber ?x|uber ?pool'
                r'|(?:uber ?)?(?:black ?suv|black|comfort ?electric|comfort|share|pet'
                r'|green|wav|connect|assist|premier|select|reserve|priority|electric))')
PRODUCT_TAG = r'(?:(?:e?xclusive|early [lt]ook)\b ?[x×]? ?)?'
PRODUCT_BEFORE_PAY = re.compile(PRODUCT_NAME + r' ?' + PRODUCT_TAG + r'\+? ?$',
                                re.IGNORECASE)
PRODUCT_TOP = re.compile(r'^[^A-Za-z0-9]{0,3}' + PRODUCT_NAME
                         + r' (?:e?xclusive|early [lt]ook)\b', re.IGNORECASE)
PRODUCTS = {
    'uberxxl': 'UberXXL', 'uberxl': 'UberXL', 'uberxshare': 'UberX Share',
    'uberx': 'UberX', 'uberpool': 'UberX Share', 'share': 'UberX Share',
    'blacksuv': 'Black SUV', 'black': 'Black', 'comfortelectric': 'Comfort Electric',
    'comfort': 'Comfort', 'pet': 'Pet', 'green': 'Green', 'wav': 'WAV',
    'connect': 'Connect', 'assist': 'Assist', 'premier': 'Premier',
    'select': 'Select', 'reserve': 'Reserve', 'priority': 'Priority',
    'electric': 'Electric',
}


def product_name(said):
    """The short name for a product as matched by PRODUCT_NAME."""
    key = re.sub(r'[^a-z]', '', said.lower())
    if key not in PRODUCTS and key.startswith('uber'):
        key = key[4:]
    return PRODUCTS.get(key)


def ride_product(text, pay, where):
    """The ride product a card's text prints, or None: see PRODUCT_NAME.
    `where` is find_pay's (amount, position) list; the payout is the first
    of its amount, as one_card takes it."""
    if SCREEN_DD_OFFER.search(text):
        return None
    at = next((pos for v, pos in where if v == pay), None) if pay is not None else None
    m = PRODUCT_BEFORE_PAY.search(text[max(0, at - 48):at]) if at is not None else None
    m = m or PRODUCT_TOP.search(text)
    return product_name(m.group(1)) if m else None


# How much of the payout the card says is Uber's Boost+ or DoorDash's Peak
# Pay, for the panel to say "incl. $2.93 Boost" under the pay (the owner, Nov
# 2026, from the evening's snaps). A LABEL, like the Exclusive tag above: it
# feeds no pay, minutes, miles, verdict, rate or rule, and the payout it is
# part of is still find_pay's alone (PAY_PART is what keeps these figures
# from ever being taken as the pay; this only reads the amount back out).
# The three shapes the cards print —
#
#     $2.93 Boost+ included        Uber's Boost+ card, 17 Nov 2026
#     +$1.50 Boost+   +$2.00 Peak Pay        a plus, the figure, the word
#     Boost +$3.00                 the word, a plus, the figure
#
# — and only with the cents read: "+$050 included" was fifty dollars twice on
# the owner's shift (PAY_CHIP), and a boost of $293 under a $9.09 headline is
# a lens's lost decimal, not a figure to print beside the pay. None where the
# card printed none, where two shapes disagree on the amount, and where the
# amount is not less than the payout it is part of. Asked of this card's own
# words (`mine`), so a second card in the frame lends it nothing. Peak Pay
# only in the plus-first shape: "Busy + Peak Pay", the banner on fourteen of
# the week's offers, prints no amount, and its plus is not this one's. The
# JavaScript twin is boostOf.
BOOST_AMOUNT = r'[$S§]\s?(\d{1,2}[.,]\d{2})'
BOOST_SAID = re.compile(
    r'(?:^|[^\w.])' + BOOST_AMOUNT + r'\s*boost\s*\+?\s*incl(?:uded|\.)?\b'
    + r'|\+\s*' + BOOST_AMOUNT + r'\s*(?:boost|peak\s*pay)\b'
    + r'|\bboost\s*\+\s*' + BOOST_AMOUNT,
    re.IGNORECASE | ASCII)


def boost_of(text, pay):
    """The Boost+ or Peak Pay amount a card's text prints, or None: see
    BOOST_SAID. Display only."""
    seen = set()
    for m in BOOST_SAID.finditer(text or ''):
        amount = next(g for g in m.groups() if g is not None)
        seen.add(round2(float(amount.replace(',', '.'))))
    if len(seen) != 1:
        return None
    boost = seen.pop()
    if not boost > 0 or (isinstance(pay, (int, float)) and not boost < pay):
        return None
    return boost


SCREEN_UBER_OFFER = re.compile(
    r'\d ?min\w* ?\( ?\d|\bmi\)? ?total\b|includes expected tip|\bincl[.,]? ?tip\b'
    r'|\bexclusive\b|est[.,]? ?delivery|\bverified\b|avg[.,]? ?wait time'
    r'|early [lt]ook|fast charger|matching may take', re.IGNORECASE | ASCII)
SCREEN_DD_ELSEWHERE = re.compile(
    r'pick ?up from\b|current task|pause orders|decline this offer|this dash so far'
    r'|dash summary|continue dashing', re.IGNORECASE | ASCII)
# DoorDash's screens of an order TAKEN (the owner's snaps of 31 Oct, an Uber
# and a DoorDash order in the car at once). Until then all of them were
# 'unknown' (SCREEN_DD_ELSEWHERE), so nothing read off them said which app it
# was, and a bare "Deliver to <name> / <Town>, GA <zip>" fell through to
# SCREEN_NAV's "deliver to" and was typed Uber's navigation: its town filed as
# the UBER order's end.
#
#   dd.deliver  "Deliver to <name>" with DoorDash's own words on the frame
#               ("Current task", "Pause orders", "<n> min to complete", "This
#               offer $", "This dash"), its navigation's "Dropoff" alone on a
#               line over "<n> min Start", or with a town and a ZIP and no street
#               on the line under it — DoorDash prints the customer's town and
#               ZIP before the pickup; Uber's sheet prints "<Town>, GA" with
#               no ZIP under a street (the corpus's sheets), and its collapsed
#               "Deliver to <name>" sits under the bar with nothing after.
#   dd.pickup   "Pickup for <name>" opening a line: DoorDash's store screen
#               (the store's name, its branch in brackets, its door), never a
#               customer's. And "Pickup from <store>" with "Order includes"
#               under it (dd_pickup_from; the snap of 31 Oct, 19:14, read after
#               an accept): the same store screen in the popup's dress, the
#               order's contents on it — see POPUP_ORDER.
SCREEN_DD_DELIVER = re.compile(r'\bdeliver(?:ing)? to\b|(?:^|\n)[^A-Za-z0-9\n]{0,3}dropoff[^A-Za-z0-9\n]{0,3}(?:\n|$)',
                               re.IGNORECASE | ASCII)
SCREEN_DD_OWN = re.compile(r'current task|pause orders|\d ?min to complete|this offer\b'
                           r'|this dash\b|\d ?min start\b', re.IGNORECASE | ASCII)
SCREEN_DD_PICKUP = re.compile(r'^[^A-Za-z0-9]{0,4}pick ?up for\b', re.IGNORECASE | ASCII)
DD_TOWN_ZIP = re.compile(r'^[A-Za-z][A-Za-z .\'-]{1,30},? ?[A-Z]{2} ?\d{5}(?:-\d{4})?$', ASCII)


def dd_town_after_deliver(text):
    """Whether a "Deliver to <name>" line (a name on it) has straight under it
    a town with its state and ZIP and nothing else, and the frame carries no
    navigation bar: DoorDash's customer before the pickup (dd.deliver). Uber's
    "Deliver to" over a street, or a bare "Deliver to", is not."""
    if NAV_BAR_LINE.search(text):
        return False
    lines = [normalize(l) for l in re.split(r'[\r\n]+', text)]
    lines = [l for l in lines if l]
    for i, l in enumerate(lines):
        m = re.search(r'\bdeliver(?:ing)? to\b(.*)$', l, re.IGNORECASE)
        if m:
            return bool(re.search(r'[A-Za-z]{2}', m.group(1))) and i + 1 < len(lines) \
                and bool(DD_TOWN_ZIP.match(lines[i + 1]))
    return False


DD_PICKUP_HOUSE = re.compile(r'^\W{0,3}(\d{1,6}[A-Za-z]? [A-Za-z0-9][A-Za-z0-9 .\'-]{2,60})$', ASCII)
DD_PICKUP_TAIL = re.compile(r'^\W{0,3}((?:north|south|east|west|n|s|e|w|ne|nw|se|sw|northeast'
                            r'|northwest|southeast|southwest)\b)?\s*,?\s*([A-Za-z][A-Za-z .\'-]{1,30})'
                            r'(?:,? ?([A-Z]{2})(?: ?(\d{5}))?)?\W{0,3}$', re.IGNORECASE | ASCII)


# How far under "Pickup from" the store's door may sit on the taken order's
# screen, in lines: the one read had it 4 under (the store, "Order includes",
# one item between). An order of several items lists each, so the popup's
# POPUP_REACH would lose the door behind a third item; 8 is the label, a
# wrapped name, "Order includes" and four items. CHOSEN, not measured.
DD_FROM_REACH = 8


def dd_pickup_from(text):
    """Whether `text` is DoorDash's pickup screen for an order taken in the
    popup's dress: a "Pickup from" line with an "Order includes" line under
    it, within DD_FROM_REACH (see POPUP_ORDER). Never with an offer's own
    furniture on the frame (SCREEN_DD_OFFER: a payout's "incl. tips", "3
    stops (", "Customer dropoff"): the popup drawn over a card stays the
    popup, whatever it lists."""
    t = str(text or '')
    if SCREEN_DD_OFFER.search(t):
        return False
    lines = [normalize(l) for l in re.split(r'[\r\n]+', t)]
    lines = [l for l in lines if l]
    for i, l in enumerate(lines):
        if POPUP_PICKUP.match(l):
            return any(POPUP_ORDER.match(x) for x in lines[i + 1:i + 1 + DD_FROM_REACH])
    return False


def _dd_from_door(lines):
    """The store's door off the "Pickup from ... Order includes" screen
    (dd_pickup_from), read as place_popup reads its street and town: the
    first house-number line under the label within DD_FROM_REACH that cuts
    as a street (_sheet_street — an item such as "2 Garden Salad" has no
    street type), the town after it on its line or on the line under it.
    The store's name: the lines between the label and "Order includes", the
    icon at their right taken off. None when no door reads."""
    head = next((i for i, l in enumerate(lines) if POPUP_PICKUP.match(l)), None)
    if head is None:
        return None
    order = next((i for i in range(head + 1, min(len(lines), head + 1 + DD_FROM_REACH))
                  if POPUP_ORDER.match(lines[i])), None)
    for s in range(head + 1, min(len(lines), head + 1 + DD_FROM_REACH)):
        m = POPUP_HOUSE.match(lines[s])
        if not m:
            continue
        street = _sheet_street(m.group(1))
        if street is None:
            continue
        street, rest = street
        tail = re.match(r'^\s*,\s*(.+)$', rest)
        bare = POPUP_STATE_ZIP.match(rest)
        town = None
        if tail and _sheet_town(tail.group(1)):
            town = _sheet_town(tail.group(1))
        elif bare and bare.group(1).upper() in STATES and a_zip(bare.group(2)):
            town = (None, bare.group(1).upper(), a_zip(bare.group(2)))
        elif s + 1 < len(lines):
            town = _sheet_town(lines[s + 1])
        if town is None:
            continue
        upto = order if order is not None and order < s else s
        words = [POPUP_NAME_JUNK.sub('', PLANNER_EDGE.sub('', l)) for l in lines[head + 1:upto]]
        name = ' '.join(w for w in words if re.search(r'[A-Za-z]{2}', w)) or None
        city, state, zipcode = town
        parts = [street] + ([city] if city else []) \
            + (['%s %s' % (state, zipcode)] if zipcode else [])
        return {'line': ', '.join(parts), 'street': street, 'city': city,
                'state': state, 'zip': zipcode, 'name': name}
    return None


# What may follow a door's street type on DoorDash's pickup screen: a road's
# number ("Hwy 63"), a quadrant, then the line's end, the town's comma, or a
# suite. See _dd_door_shaped.
DD_DOOR_AFTER_TYPE = re.compile(r'^\.?(?:\s+\d{1,4}\b)?(?:\s+(?:NW|NE|SW|SE|N|S|E|W)\b\.?)?'
                                r'\s*(?:$|[,#]|(?:ste|suite|unit|apt|bldg)\b)', re.IGNORECASE | ASCII)
# A count of minutes or items is never a door ("9 min to complete", "2 items").
DD_NOT_DOOR = re.compile(r'^\d{1,3} ?(?:min|mins|minutes?|items?|orders?|x)\b', re.IGNORECASE | ASCII)


def _dd_door_shaped(body):
    """Whether a house-number line on DoorDash's pickup screen is a door: its
    LAST street type ends the street (DD_DOOR_AFTER_TYPE), and it is no count
    of minutes or items.

    DD_PICKUP_HOUSE alone took any number and words as the store's door
    (review of 6 Nov; invented): "9 min to complete" and an item's "2 Chicken
    Sandwich" were sent as the DoorDash order's pickup (scan_pi
    emit_pickup_seen), and server.js filed them at rank 'label' over the
    card's pickup. _dd_from_door asks the same of the popup-dressed screen
    (_sheet_street: no street type, no door); the LAST type is asked here so
    an item with a type word inside it ("3 Way Combo", "1 Street Taco") is
    still no door, while "120 Court St" is one. A store whose line printed
    no type is not pinned off this screen: the card's pickup stands."""
    if DD_NOT_DOOR.match(body):
        return False
    ends = list(SHEET_STREET_END.finditer(body))
    if not ends:
        return False
    # (SHEET_STREET_END takes a quadrant after the type; the type's own end
    # is wanted, so the quadrant is read again by DD_DOOR_AFTER_TYPE.)
    last = ends[-1]
    typed = re.match(r'[A-Za-z]+', body[last.start():])
    return bool(DD_DOOR_AFTER_TYPE.match(body[last.start() + typed.end():]))


def dd_pickup_door(text):
    """The store's door on DoorDash's pickup screen (dd.pickup): {'line',
    'street', 'city', 'state', 'zip', 'name'} or None. The house-number line
    after "Pickup for <name>", and the line under it when that line is the
    street's quadrant and the town ("810 <Name> Parkway / Northwest,
    <Town>": DoorDash spells the type and the quadrant out and wraps the
    line). `name` is the store's, the first line after the header, its
    bracketed branch label cut off. Never a customer's: the screen names the
    customer only in its header. On the "Pickup from ... Order includes"
    screen (dd_pickup_from), the popup's layout: _dd_from_door."""
    t = str(text or '')
    if screen_type(t)['screen'] != 'dd.pickup':
        return None
    lines = [normalize(l) for l in re.split(r'[\r\n]+', t)]
    lines = [l for l in lines if l]
    head = next((i for i, l in enumerate(lines) if SCREEN_DD_PICKUP.match(l)), None)
    if head is None:
        return _dd_from_door(lines) if dd_pickup_from(t) else None
    for i in range(head + 1, min(len(lines), head + 6)):
        m = DD_PICKUP_HOUSE.match(lines[i])
        if not m or not re.search(r'[A-Za-z]{3}', m.group(1)) or not _dd_door_shaped(m.group(1)):
            continue
        street, city, state, z = m.group(1).strip().rstrip('.,'), None, None, None
        if ',' in street:
            street, rest = [x.strip() for x in street.split(',', 1)]
            city = rest or None
        elif i + 1 < len(lines):
            tail = DD_PICKUP_TAIL.match(lines[i + 1])
            if tail and (tail.group(1) or ',' in lines[i + 1]):
                if tail.group(1):
                    street = street + ' ' + tail.group(1).capitalize()
                city = tail.group(2).strip().title()
                state = tail.group(3).upper() if tail.group(3) else None
                z = tail.group(4)
        name = re.split(r'\s+[-(]', lines[head + 1])[0].strip() if head + 1 < i else None
        parts = [street] + ([city] if city else []) + (
            [state + (' ' + z if z else '')] if state else [])
        return {'line': ', '.join(parts), 'street': street, 'city': city,
                'state': state, 'zip': z, 'name': name or None}
    return None


SCREEN_PICKUP_NAV = re.compile(r'note from business|pick ?up in store|pick ?up order',
                               re.IGNORECASE | ASCII)
# Uber's navigation bar, "6 min © 1.7 mi": minutes, a dot, miles, no bracket.
# Named on its own as well because parse() takes it for an offer's leg and the
# lines under it for a place; see nav_without_bar.
NAV_BAR = r'(?:\d|\b[lLIO])[\dlI]? ?min ?[©Oo0@] ?[\dO]{0,3}(?:[.,]\d)? ?mi\b'
NAV_BAR_LINE = re.compile(NAV_BAR, re.IGNORECASE | ASCII)
SCREEN_NAV = re.compile(
    r'\bdeliver(?:ing)? to\b|dropoff type|meet at (?:the )?door|complete delivery'
    r'|arriving soon|expected by \d'
    r'|' + NAV_BAR,
    re.IGNORECASE | ASCII)
# The speed-limit sign, which Uber draws while it navigates: the last thing
# asked, so the idle map's own words decide first.
SCREEN_LIMIT = re.compile(r'\blimit\b', re.IGNORECASE | ASCII)
# Uber's wait after an Early look is accepted: the card's badge is still on
# it, and no offer is.
SCREEN_MATCHING = re.compile(r'matching in progress', re.IGNORECASE | ASCII)
SCREEN_DD_FINDING = re.compile(r'finding offers|wait for offers|zone offer wait'
                               r'|likely to get offers', re.IGNORECASE | ASCII)
SCREEN_UBER_FINDING = re.compile(r"finding trips|\by?ou.?re online", re.IGNORECASE | ASCII)

# The delivery app's own word that a delivery is DONE: the screen it shows
# after the driver completes one. server.js puts the order down on it, behind
# `"screenDrop": true` (see deliveredArrived there); this only reads it.
#
# What is on record, searched 22 Oct 2026 over the Sep week's 23,693 distinct
# frame texts and the 12, 16 and 19 Oct shift journals' screen rows (1,701 in
# the 19 Oct file, which holds the other two): ONE completion screen, DoorDash's,
# read four times in one delivery in September —
#
#     This dash so far / Total online time 25 min / Offers accepted 1 out of 7
#     / This offer v $8.95 / Continue dashing
#
# — and no Uber completion screen at all. Screen rows are only the frames read
# after a card, so the shifts' silence is not evidence that none was shown.
#
# DoorDash: "This dash so far" AND "This offer $X" on one screen, the two lines
# all four reads carry ("Continue dashing" was cut off one). Not "This offer
# $X" alone: DoorDash's pane DURING a task prints it too, over "This dash
# $0.00", "Current task", "Deliver to <name>", "9 min to complete" and "Pause
# orders after delivery" (two reads on record), which is before the drop. Not
# "Dash summary": that is the end of the dash, shown with or without a
# delivery before it.
#
# Uber: "Delivery completed" or "Trip completed" on one line, the word order
# that is not the slider. Public knowledge, not a reading: no file on record
# holds it, which is why the put-down is off until a snap of the real screen
# says what it prints. Refused with DoorDash's own words on the screen
# (DELIVERED_NOT_UBER). Not "You earned $X" (a Quest or the week's earnings
# says it at any time) and not "Rate"/"How was" (Uber asks about the store
# after the PICKUP).
#
# Never with anything that comes BEFORE the drop on the same screen
# (DELIVERED_NOT): Uber's "Complete delivery" slider, "Enter delivery PIN"
# and "Confirm order" — all three read on the 19 Oct shift's navigation screen
# or the store's — DoorDash's task pane, and the dash's summary. One line at a
# time ([ \t], never \s): "...after delivery" over "Complete delivery" is not
# "delivery complete".
DELIVERED_DD = re.compile(r'this[ \t]*dash[ \t]*so[ \t]*far', re.IGNORECASE | ASCII)
DELIVERED_DD_PAY = re.compile(r'this[ \t]*offer\b[^\n$\d]{0,6}\$[ \t]?(\d{1,3}[.,]\d{2})\b',
                              re.IGNORECASE | ASCII)
DELIVERED_UBER = re.compile(r'\b(?:delivery|trip)[ \t]+completed?\b', re.IGNORECASE | ASCII)
DELIVERED_NOT = re.compile(
    r'complete[ \t]*delivery|delivery[ \t]*pin|confirm[ \t]*order|current[ \t]*task'
    r'|to[ \t]+complete\b|pause[ \t]*orders|\bdeliver(?:ing)?[ \t]+to\b|dash[ \t]*summary'
    r'|\bswipe\b|\bslide[ \t]+to\b', re.IGNORECASE | ASCII)
DELIVERED_NOT_UBER = re.compile(r'\bdash(?:er|ing)?\b|door[ \t]*dash', re.IGNORECASE | ASCII)
# The customer, where the screen names one: "Delivered to <Name>", the first
# name and an initial as the apps print them. Only ever a cue between two
# orders of one app in the car (server.js); it does not make the screen.
DELIVERED_TO = re.compile(r"\b[Dd]elivered[ \t]+[Tt]o[ \t]+([A-Z][A-Za-z'-]{1,20}"
                          r"(?:[ \t]+[A-Z][A-Za-z]{0,20}\.?)?)", ASCII)
DELIVERED_AMOUNT = re.compile(r'\$[ \t]?(\d{1,3}[.,]\d{2})\b', ASCII)


def delivered_screen(text):
    """{'app', 'screen', 'pay', 'name'} when `text` is a delivery app's screen
    from AFTER a delivery was completed, else None. `pay` is the figure the
    screen gives the delivery (DoorDash's "This offer $X"; Uber's one dollar
    figure, when it prints exactly one), `name` the customer it names. Both
    None where not printed. See DELIVERED_DD above for what each shape rests
    on, and for every screen refused because it comes before the drop."""
    text = str(text or '')
    if DELIVERED_NOT.search(text):
        return None
    name = DELIVERED_TO.search(text)
    name = name.group(1).strip() if name else None
    if DELIVERED_DD.search(text):
        pay = DELIVERED_DD_PAY.search(text)
        if pay is None:
            return None
        return {'app': 'doordash', 'screen': 'dd.delivered',
                'pay': float(pay.group(1).replace(',', '.')), 'name': name}
    if DELIVERED_UBER.search(text) and not DELIVERED_NOT_UBER.search(text):
        amounts = set(float(a.replace(',', '.')) for a in DELIVERED_AMOUNT.findall(text))
        return {'app': 'uber', 'screen': 'uber.delivered',
                'pay': amounts.pop() if len(amounts) == 1 else None, 'name': name}
    return None


def nav_without_bar(text):
    """`text` with every line carrying Uber's navigation bar (NAV_BAR) taken
    out. The bar is minutes and miles like a card's leg, and parse() reads it
    as one: on the 12 Oct shift 10 of the 179 reads typed uber.nav came out
    with a place and no payout, every one with the bar on it. What the bar
    is, is the scanner's question to ask of a navigation screen (digest()'s
    `an_offer`, rpi/scan_pi.py); this only takes it out."""
    return '\n'.join(l for l in re.split(r'[\r\n]+', str(text or ''))
                     if not NAV_BAR_LINE.search(l))


def screen_type(text):
    """{'app': 'uber'|'doordash'|None, 'screen': one of SCREENS} for `text`, a
    reading of the phone's screen. `app` follows from the screen and is None
    only for 'unknown'. See the table above for what each one is."""
    screen = _screen(str(text or ''))
    app = ('doordash' if screen.startswith('dd.') else
           None if screen == 'unknown' else 'uber')
    return {'app': app, 'screen': screen}


def _screen(text):
    if SCREEN_DD_SWITCH.search(text):
        return 'dd.switch'
    if SCREEN_MATCHING.search(text):
        return 'unknown'
    if SCREEN_RADAR.search(text) and SCREEN_UBER_OFFER.search(text):
        return 'tripRadar'
    if place_popup(text) is not None:
        return 'dd.placePopup'
    if SCREEN_DD_OFFER.search(text):
        return 'dd.offer'
    if SCREEN_ADDON.search(text):
        return 'uber.addon'
    if SCREEN_UBER_OFFER.search(text):
        return 'uber.offer'
    # Every line, the bar's included: _planner_lines stops above the bar.
    lines = [normalize(l) for l in re.split(r'[\r\n]+', text)]
    if find_planner(text) is not None or any(SCREEN_PLANNER.match(l) for l in lines):
        return 'uber.planner'
    # After the offers, as an offer card lands on top of it; before DoorDash's
    # other screens, whose words ("this dash so far") it carries.
    done = delivered_screen(text)
    if done is not None and done['app'] == 'doordash':
        return 'dd.delivered'
    if done is not None:
        return 'uber.delivered'
    if SCREEN_DD_DELIVER.search(text) and (SCREEN_DD_OWN.search(text)
                                           or dd_town_after_deliver(text)):
        return 'dd.deliver'
    if any(SCREEN_DD_PICKUP.match(normalize(l)) for l in re.split(r'[\r\n]+', text)) \
            or dd_pickup_from(text):
        return 'dd.pickup'
    if SCREEN_DD_ELSEWHERE.search(text):
        return 'unknown'
    if SCREEN_PICKUP_NAV.search(text):
        return 'uber.pickupNav'
    if SCREEN_NAV.search(text):
        return 'uber.nav'
    if SCREEN_DD_FINDING.search(text):
        return 'dd.finding'
    if SCREEN_UBER_FINDING.search(text) or SCREEN_RADAR.search(text):
        return 'uber.finding'
    if SCREEN_LIMIT.search(text):
        return 'uber.nav'
    return 'unknown'


# The card saying, in its own words, that it is not going to tell you where the
# job ends. Uber prints this instead of an address on a delivery offer, and it
# is furniture, in a fixed place, meaning exactly one thing.
#
# Measured on 103 offers off this driver's own rig: 48 print it, and on every
# one of those the card names the merchant and nothing else. Not one of the 103
# prints this sentence AND a second real place, so believing it costs nothing.
#
# On that export it refuses nothing the rule below would not also have refused —
# the invented destination was the merchant's own name every time. It is kept
# because it is the card stating the fact directly, where the other rule depends
# on the invention happening to contain the merchant's name, which is an
# accident of how this reader fails rather than something to rely on.
# Screens that are the app talking about ITSELF, not offering a job.
#
# parse() has no offer-card token it can require. 79 of the owner's own 272
# recorded cards carry none of "Accept", "Decline", "Guaranteed" or "Pickup" —
# they are ride offers that read as a payout, a rating and two legs — so
# demanding a positive anchor would refuse a third of the real traffic. The
# only thing that can be required is the ABSENCE of the app's own furniture.
#
# Two screens in those 272 produced a verdict, and both were confident:
#
#   "Drive i & x / a 8 50 min $ 50 min $120 / 5 min (2.3 mi) / @ Add stops
#    < Share o"          -> $120, 105 min, 2.3 mi, $68.18/hr, ACCEPT, green
#
#   "$12.55 / This dash / Hong Kong Chinese / Finding offers. / You're in a
#    good place to wait for offers"   -> $12.55, 2 min, $376.50/hr, CLOSE CALL
#
# The first is Uber's route planner. The second is DoorDash's idle screen — the
# app saying in so many words that it has NO offers — with the dash's takings so
# far read as a payout. Neither is catchable by the numbers: $68/hr is an
# ordinary rate, and $12.55 is under the flat pay cap doubt() applies below ten
# minutes.
#
# TWO phrases, and both earn their place. Four were written first — the other
# two were "good place to wait" and "this dash", off the same DoorDash screen —
# and mutation testing showed the screen was already caught by "finding offers"
# without them. A pattern nothing can show is dead weight, and a comment
# claiming each phrase is necessary would have been false for half of them. If
# a future card needs another, it will arrive with a card attached.
#
# These two are each the ONLY evidence against their own phantom: "add stops"
# for the route planner, "finding offers" for the idle screen, including the
# second frame of it where most of the text did not survive the read.
#
# And Uber's own idle screen, which had no phrase at all: the online map, with
# its sheet saying "You're online" or "Finding trips", the day's takings in a
# pill at the top ("$0.00") and, since the Trip Radar pill arrived, "Trip
# Radar 2" over the map. It parsed as `notAnOffer: false`, so a frame of it that
# read a payout or a leg off the map was a card as far as anything here could
# say. Measured on the journal on file (12,367 offer rows, 1,237 screen rows):
# "you're online" is on 124 screen rows and no offer row, "finding trips" on 54
# screen rows and no offer row, and no screen row carries both — so, as with
# the two above, each is the only evidence on its own screens. "You are online"
# is the same sheet in the corpus's map-noise frame.
#
# NOT "Trip Radar", which is the obvious phrase and the wrong one. The pill
# sits over the map behind an offer card too, and bleeds into the card's own
# reading: it is on 308 offer rows, 169 offers, two of them on 12 Oct alone. Nor
# a bare "online", which an Uber Reserve card prints as "Be online by".
#
# And DoorDash's screen after a delivery (delivered_screen): "This offer $8.95"
# read as the payout and "Total online time 25 min" as the minutes, so the one
# on record (30 Aug 2026) went on the journal as an offer, WARN, ready for a
# ✓ Took. "This dash so far" is on its four reads and on no other of the
# 26,039 distinct texts the 19 Oct journal holds.
NOT_AN_OFFER = re.compile(
    r'add\s*stops'                 # Uber's route planner
    r'|finding\s*offers'           # DoorDash, with no offers to show
    r'|you(?:\W{0,3}re|\s*are)\s*online'   # Uber's online map, waiting
    r'|finding\s*trips'            # ...and the same sheet while it searches
    r'|this\s*dash\s*so\s*far',    # DoorDash, after a delivery (delivered_screen)
    re.IGNORECASE | ASCII)


DROPOFF_NOT_STATED = re.compile(r'custom[ea]r\s*drop\s*-?\s*off', re.IGNORECASE | ASCII)


# THE DROPOFF'S SHAPE on DoorDash's stops card. The owner's snaps of 31 Oct
# show the two ways the card ends its list of stores:
#
#     Customer dropoff                     <- ONE customer...
#     [Drop off 2 orders]                  <- ...with this many orders, or
#     Multiple dropoffs (2 stops)          <- this many customers
#
# The first is two bags to one door; the second is two doors. The rig had
# `manyDropoffs` on the offer line (scan_pi.says_many_dropoffs, true or false)
# and nothing that said HOW many: Map view drew the one map label it had as if
# it were the whole job's end. dropoff_shape gives the number of dropoffs the
# card printed (1 for "Customer dropoff", N for "Multiple dropoffs (N stops)",
# None when the card said neither or the count did not read) and the orders
# under a lone "Customer dropoff" ("Drop off N orders", else None). Asked only
# of a stops card (STORES_LINE): Uber prints "Customer dropoff" too, where it
# means the address is held back, not that there is one door — endRefused
# already says that, and this is not a second word for it. Real digits, as
# STOPS_COUNT: a count is shown, never priced, and a slipped one is no count.
# Many beats one on a frame that holds both words, the cautious side for
# anything that files a popup onto the card (Assemble.popup).
DROPOFFS_MANY = re.compile(r'multiple\s*drop\s*-?\s*offs?\s*(?:\(\s*(\d{1,2})\s*stops?)?',
                           re.IGNORECASE | ASCII)
DROPOFF_ORDERS = re.compile(r'drop\s*-?\s*off\s*(\d{1,2})\s*orders?\b', re.IGNORECASE | ASCII)


def dropoff_shape(text):
    """(dropoffs, orders) off DoorDash's stops card, or (None, None). See
    DROPOFFS_MANY above."""
    text = text or ''
    if not STORES_LINE.search(text):
        return None, None
    m = DROPOFFS_MANY.search(text)
    if m:
        n = int(m.group(1)) if m.group(1) else None
        return (n if n is not None and n >= 2 else None), None
    if not DROPOFF_NOT_STATED.search(text):
        return None, None
    m = DROPOFF_ORDERS.search(text)
    n = int(m.group(1)) if m else None
    return 1, (n if n is not None and n >= 1 else None)


def _the_other_end(ends, i, mine):
    """Whether the card put entry `i` at the end that is NOT the one asked for.

    The layout NARROWS each scan; it does not replace it. Both rules below go
    on scanning the whole list in the direction they always did, with every
    guard they always had, and this drops the entries the card says belong to
    the other end. Where the list order and the layout agree — which is 99% of
    the owner's week — the answer is the one that was there before.

    Two rounds of measurement forced this shape, and both were the second fault
    class arriving inside a fix for the first:

      - "take the entry the card put at this end" replaced the scan outright,
        and swapped six pickups for a WORSE reading of the same street
        (`Georgia State Route 3 & Green St PI NW, Solvane` became `NW,
        Solvane`, `Penny Ln SE, Harrowen` became `Penny Ln SE`).
      - skipping the guards along with the scan cost row 90 its destination:
        `Gorrel Springs`, a bare town the card printed at the far end, is
        refused by _same_place against a pickup of `New Velliand Rd, Gorrel
        Springs` — and that refusal is doing real work, not decoration.

    `None` here means the card did not say, which is not the same as the card
    saying "the other one", and must not be treated as it. Most entries are
    None: only the two-leg layout speaks at all.
    """
    at = ends[i] if ends is not None and i < len(ends) else None
    return at is not None and at != mine


def find_dropoff(places, text=None, ends=None):
    """Where the job ENDS, or None when the card did not say.

    The driver's own description of these cards: "the drop off locations will
    always pretty much be someone's home address and not the restaurant". So
    the dropoff is the last place the card named, unless that place is a shop,
    and unless the card printed it at the START end —
    and a shop is a name the card bracketed, which is the card's own grammar
    rather than a list of chains.

    Measured over 562 cards that name any place: the last one is a bracketed
    shop on 9 of them, every one a card where only the merchant read at all, so
    the honest answer there is None rather than the restaurant.

    Two other shapes land here and both come out right. A ride card names the
    pickup street and then the dropoff street, so the last is still the end. And
    an address split across two entries — "Northeast Expy NE & Westcheste" then
    "Ln NE, Solvane" — leaves the tail last, which is the half carrying the town.
    """
    # The card said so itself. Nothing below can improve on that.
    if text and DROPOFF_NOT_STATED.search(text):
        return None
    started_at = find_pickup(places, ends)
    for i in range(len(places or []) - 1, -1, -1):
        place = places[i]
        # The card printed this name against the FIRST leg, which is where the
        # job starts. Every rule below is an inference off the STRING; this is
        # where Uber put the words, and it outranks them. See place_ends.
        #
        # It is what rows 213, 811 and 812 of the owner's week needed: two
        # readings of the pickup's own street that _same_place cannot join are
        # two entries, the last entry wins this scan, and the destination — in
        # the middle of the list, read cleanly on every frame — was dropped. A
        # gap is not the same as a wrong answer, and those rows had the wrong
        # answer written into an append-only file.
        if _the_other_end(ends, i, 1):
            continue
        if PLACE_IS_A_SHOP.search(place):
            continue
        # ...and a place the card LABELLED as the pickup is a pickup, bracket or
        # no bracket. Without this, the delivery card that prints "@ Pickup
        # Crumbl" and nothing else offers "Crumbl" as a destination: 112 of the
        # 135 dropoffs the rig could not place on a map were exactly this, an
        # unbracketed shop name standing in for somebody's front door. The word
        # has to end right where the place begins, or "Avg. wait time at pickup:
        # 1 min 10 mins (4.6 mi) N Vosk Pkwy NW" would disown a real address.
        if text and _labelled_pickup(text, place):
            continue
        # ...and where a job starts is not where it ends, whatever else is true.
        #
        # The rule above can only refuse a place it can find in this frame's
        # text, and `places` is a union across every frame while `text` is one
        # frame — so the merged string is often not in this text at all, the
        # search returns -1, and the merchant is offered as a destination.
        #
        # Measured on 103 offers off this driver's rig: the old code recorded 57
        # dropoffs and 35 of them were this, the restaurant the driver was
        # collecting from, recorded as where the customer lives. It is the
        # commonest wrong answer the parser gave, and the reason a map of these
        # rows could not be drawn.
        if started_at and _same_place(started_at, place):
            continue
        return place
    return None


def _place_key(value):
    return re.sub(r'[^a-z0-9]', '', (value or '').lower())


def _same_place(a, b):
    """One end of the job wearing two readings of the same words.

    Containment rather than equality, because the two ends come from different
    frames as often as not and one carries a tail of map furniture the other
    does not — "Chuy's nae" beside "Chuy''s heey". A real dropoff does not
    contain the whole merchant name, so this does not join two genuinely
    different places.

    Deliberately not `same_place()`, which is fuzzier and better. That one is
    the Pi's alone, for merging across frames; this rule runs in both ports and
    the shared corpus holds them to the same answers, so it has to be something
    the JavaScript can do identically.
    """
    x, y = _place_key(a), _place_key(b)
    if not x or not y:
        return False
    return x in y or y in x


def _labelled_pickup(text, place):
    at = text.find(place)
    if at <= 0:
        return False
    # Everything before the place, not a window of it. A window was here and it
    # was an arbitrary number doing a job the letter rule already does: on all
    # 604 cards the two agree exactly, so the number was a second thing to get
    # wrong rather than a second guard.
    return bool(PICKUP_LABEL.search(text[:at]))


# The stores on DoorDash's newer card, one block each under the stops line:
#
#     @ Corner Bagel Co                    <- an icon, then the store
#     123 Maple Grove Road Northwest, Sm... <- its street, cut off by the card
#     & Pine Noodle House
#     45 Birch Street Northwest, Sm...
#     Customer dropoff                     <- or "Multiple dropoffs (2 stops)"
#
# find_places reads these as name-and-street run together, and the first one
# became the pickup with whatever the map put in front of it: the 12 Oct
# shift's 21 DoorDash offers, re-parsed, gave 5 with no pickup at all and
# others beginning with the map's glyphs (`S &, <store>`, `E 2 / @ <store> '`)
# or running on into the street (`<STORE> ; 70 <street>…`).
# The card's own lines say which line is a name: the one above a street.
# A street begins with a house number, ends where the card cut it (`...`), or
# carries a street word beside a comma — the 16:03 card lost its number to the
# map (`. : <name> Parkway Northwest, <town>`). The icon in front is `@`, `&`,
# `f` or map texture: a name starts at the first capitalised word among the
# line's first four, and where there is none, a short token holding no letter,
# or one letter alone, in the first three is cut with everything before it.
#
# Asked only whether a line is a street, never where, so two of its four arms
# are anchored for time and not for meaning. "A comma with a street word after
# it" is true of some comma exactly when it is true of the first, so that arm
# starts at the first comma (`^[^,]*`) rather than at every one: on a line of
# "1,1,1,…" each comma re-read the rest of the line, n²/2 — 0.70 s of
# find_stores on 4 kB of it, measured here. And a run of dots is tried from its
# first dot only (`(?<!\.)`), which a run ending the line matches whenever a
# later dot of it would. The answer on every line of the corpus and the shift's
# texts is unchanged (rpi/test_parser.py, "find_stores reads a 4 kB …").
STORE_STREET = re.compile(
    r'^\W{0,4}\d{1,6}\s+[A-Za-z].*(?:' + PLACE_STREET.pattern + r'|,|\.\.)'
    r'|(?:(?<!\.)\.{2,}|…)\s*$|^[^,]*,.*' + PLACE_STREET.pattern + r'|'
    + PLACE_STREET.pattern + r'.*,', re.IGNORECASE | ASCII)
STORE_END = re.compile(r'custom[ea]r\s*drop|multiple\s*drop|\baccept\b|\bdecline\b',
                       re.IGNORECASE | ASCII)
STORE_CHIP = re.compile(r'\b(?:pick\s*up|drop\s*off)\s*\d|\bid\s*check\b|\bage\s*21',
                        re.IGNORECASE | ASCII)
STORES_LINE = re.compile(
    r'ps\s*\(\s*' + DC + r'{1,3}(?:[.,]' + DC + r'{1,2})?\s*m(?:i|iles?)\b\s*\)',
    re.IGNORECASE | ASCII)
# The four patterns above are ASCII, so their \s is the six ASCII spaces, and
# JavaScript's is those and U+00A0, U+FEFF, U+2000-U+200A, U+2028/9, U+3000
# and more. Off one card the ports disagreed: "2 stops (2.6<U+FEFF>mi)" was
# no stops line here, so the store and its street ran together as one place
# ("Fable Grill 1200 Fable St Suite 200" against "Fable Grill"), and a chip
# "Pick<U+00A0>up 2 orders" was no chip here, so it became the store and the
# pickup. The JavaScript answers are the card's. So both ports ask these
# patterns of the line with every character of WHITESPACE's union turned into
# one space — one for one, not collapsed, so `^\W{0,4}` counts the marks in
# front of a house number as it did — and keep the raw line for the name,
# which _store_name already splits on that union.
_ONE_SPACE = re.compile(r'[\s\ufeff]')


def _spaced(line):
    """`line` with each whitespace character of either language one space."""
    return _ONE_SPACE.sub(' ', line or '')


def stops_line(text):
    """Whether `text` holds DoorDash's `N stops (X mi)` line (STORES_LINE),
    whatever space the reader put in it. See _spaced. What pipeline asks of a
    read, so a read it calls a stops card is one find_stores reads as one."""
    return STORES_LINE.search(_spaced(text)) is not None


def _store_name(line):
    """A store line without the icon in front of it, or '' if no name is left.

    Split on WHITESPACE, the union of what the two languages call a space, and
    not on str.split()'s idea of one: that splits on U+001C-U+001F and U+0085,
    which JavaScript's \\s does not, and not on U+FEFF, which it does, so the
    two ports stored "Fable Grill" against "Fable\\x1cGrill" off one card
    (tests/fixtures/cases.json `places`). See normalize()."""
    words = [w for w in WHITESPACE.split(line) if w]
    cut = next((i for i, w in enumerate(words[:4])
                if re.match(r'[A-Z]\S*[A-Za-z]', w)), None)
    if cut is None:
        cut = 0
        for i, w in enumerate(words[:3]):
            if not re.search(r'[A-Za-z]', w) or len(w) == 1 or (
                    len(w) <= 3 and re.search(r"[^\w'’]", w, ASCII)):
                cut = i + 1
    words = words[cut:]
    while words and not re.search(r'[A-Za-z0-9]', words[-1]):
        words.pop()
    name = ' '.join(words)
    return name if re.search(r'[A-Za-z]{2}', name) else ''


# A line's space at either end, as WHITESPACE has it — the strip that goes with
# _store_name's split, for the same reason.
_STORE_EDGES = re.compile(r'^%s|%s\Z' % (WHITESPACE.pattern, WHITESPACE.pattern))


# THE STORE'S DOOR, off the line under its name (the owner's 17 Oct afternoon
# shift). The card now prints the whole address there, not a street cut off:
#
#     & <store>                                  <- the name, as above
#     113 <Name> St NE, Harrowen, 90660 GA       <- ZIP BEFORE the state
#     2530 <Name> Road, Harrowen, 30.            <- the card's edge cut the ZIP
#
# The rig kept the name alone, Map view asked the NucBox for a chain's name in
# the card's disc, got "too many to be sure", and the pickup had no pin, so the
# stack line had no pickup to measure the detour through. The line under it is
# the door, and searched as a street (map-view.js searchPlan: the house number
# is the door rule, the town is cut off at the comma and never sent) it is one
# place, where the name is every branch in the disc.
#
# The shape, all of it required except the tail: a house number (an icon of up
# to four marks in front is the reader's, as STORE_STREET allows it), a street
# with two letters in a row, a comma, a town of capitalised words with at
# least three letters and no cut mark ("Sm..." is a town the card's edge took,
# and is no town). After the town only the ZIP and the state, in either order,
# each at most once: "90660 GA", "GA 90660", either alone, or nothing. A ZIP
# under five digits is the card's edge and is dropped, and only as the LAST
# word, where the edge is. Anything else after the town ("Suite 200", a second
# line run on) refuses the whole line rather than guessing where the address
# stopped. Written out as "<n> <street>, <town>[, <ST> <ZIP>]", find_address's
# order, whatever order the card printed.
STORE_DOOR = re.compile(
    r'^\W{0,4}(\d{1,6}[A-Za-z]?\s+[^,]*?)\s*,\s*'
    r'([A-Z][A-Za-z\'-]*(?:\s+[A-Z][A-Za-z\'-]*){0,3})\s*(?:,\s*([^,]*?))?\s*$',
    ASCII)
_DOOR_ZIP = re.compile(r'\d{5}\.?\Z', ASCII)
_DOOR_STATE = re.compile(r'[A-Z]{2}\Z', ASCII)
_DOOR_CUT_ZIP = re.compile(r'\d{0,4}(?:\.+|…)?\Z', ASCII)


# ...and THE DOOR CUT BEFORE ITS TOWN. The owner's DoorDash offer of 22 Oct,
# an add-on to an Uber order in the car (the name and the street the card's;
# a business, not a customer):
#
#     @ Chick-fil-A
#     830 Osbert W Tallett Parkway North...      <- "Northwest, Tellmoor" cut
#
# No comma, so STORE_DOOR refused it; the rig asked the NucBox for the chain's
# name, got "too many to be sure", and the offer had no pickup pin and no
# route. The town is never sent (above), so the street alone is the search:
# a house number, a name with two letters in a row, a street type, and after
# the type at most ONE word, which the edge cut (a quadrant, "North" of
# "Northwest") and which is dropped — a quadrant half read is a different
# road's. A mark of the edge ("...", "…", ".") may end the line. Nothing
# else: a comma is STORE_DOOR's, and two words after the type are not a cut
# quadrant. Written out as the street alone, "<n> <name> <type>".
_DOOR_HOUSE = re.compile(r'^\W{0,4}\d{1,6}[A-Za-z]?$', ASCII)
_DOOR_WORD = re.compile(r"^[A-Za-z0-9][A-Za-z0-9'.-]*$", ASCII)
_DOOR_TYPE = re.compile(r'^(?:' + STREET_SUFFIX + r')\.?$', re.IGNORECASE | ASCII)


def store_door_cut(line):
    """The street of a store's door the card cut before its town, or None.
    See the shape above: "<n> <name> <type>", a whole two-letter quadrant
    after the type kept (NW, NE, SW, SE: no cut word is two capitals) and
    any other one word after it dropped."""
    flat = WHITESPACE.sub(' ', line or '').strip()
    if ',' in flat:
        return None
    words = re.sub(r'\s*(?:\.+|…)\s*$', '', flat).split(' ')
    # An icon in front read as marks of its own ("@ 830 ..."), as STORE_STREET
    # allows it.
    if words and re.match(r'^\W{1,4}$', words[0]):
        words = words[1:]
    # ...or as one character of its own before the house number ("1 851
    # <Name> Boulevard" on the 19 Oct journal): the icon, not the number.
    if len(words) > 1 and len(words[0]) == 1 and _DOOR_HOUSE.match(words[1]):
        words = words[1:]
    if len(words) < 3 or not _DOOR_HOUSE.match(words[0]):
        return None
    types = [i for i in range(2, len(words)) if _DOOR_TYPE.match(words[i])]
    if not types or len(words) - 1 - types[-1] > 1:
        return None
    k = types[-1]
    if not all(_DOOR_WORD.match(w) for w in words[1:k + 1]) \
            or not any(re.search(r'[A-Za-z]{2}', w) for w in words[1:k]):
        return None
    keep = words[:k + 1]
    if k + 1 < len(words) and words[k + 1] in ('NW', 'NE', 'SW', 'SE'):
        keep.append(words[k + 1])
    return re.sub(r'^\W+', '', ' '.join(keep)).rstrip('.')


# ...and THE DOOR CUT JUST AFTER ITS COMMA. The owner's DoorDash snaps of 31
# Oct, a two-store offer (names and streets invented here, the shape the
# card's):
#
#     & Lark Owl Pizza
#     4410 Fernhill Road Northwest, ...          <- the town all cut away
#     ff Maple Run Creamery
#     2516 Quillon Street, Brookvale, 301...     <- STORE_DOOR's cut ZIP
#
# The second is STORE_DOOR's and always was. The first has its comma, so
# store_door_cut refused it, and nothing after the comma for STORE_DOOR's town:
# the first store had no door and no pin, on the card the owner asked to have
# "the pins for the pickup and drop off ... captured and mapped". The street
# before the comma is WHOLE — the comma is the card's own end of it — so,
# unlike the cut-before-the-town shape, a quadrant or compass word after the
# type is kept as it is: "Northwest" there is the road's, not half of one.
# After the comma only the edge: a mark of it ("...", "…", "..") alone, or one
# capitalised word the edge took ("Sm...", a town of which nothing can be
# searched — the town is never sent anyway). That second shape was refused
# before as "a town the card's edge took is no town", which is still true; the
# street in front of it was a door all along, and is the same search a cut-
# before-the-town door is. Written out as the street alone.
_DOOR_TOWN_CUT = re.compile(r'^(.*?)\s*,\s*(?:[A-Z][A-Za-z]{0,15}\s*)?(?:\.\s*){2,}$'
                            r'|^(.*?)\s*,\s*(?:[A-Z][A-Za-z]{0,15}\s*)?…\s*$', ASCII)
_DOOR_COMPASS = re.compile(r'^(?:N|S|E|W|NE|NW|SE|SW|North|South|East|West|'
                           r'Northeast|Northwest|Southeast|Southwest)\.?$', ASCII)


def store_door_town_cut(line):
    """The street of a store's door whose town the card's edge took just after
    the comma, or None. "<n> <name> <type>[ <compass>]": a house number (icon
    marks in front dropped, as store_door_cut drops them), names with two
    letters in a row among them, a street type, and at most one word after it,
    a whole compass word. See _DOOR_TOWN_CUT."""
    flat = WHITESPACE.sub(' ', line or '').strip()
    m = _DOOR_TOWN_CUT.match(flat)
    if not m:
        return None
    street = m.group(1) if m.group(1) is not None else m.group(2)
    if ',' in street:
        return None
    words = street.split(' ')
    if words and re.match(r'^\W{1,4}$', words[0]):
        words = words[1:]
    if len(words) > 1 and len(words[0]) == 1 and _DOOR_HOUSE.match(words[1]):
        words = words[1:]
    if len(words) < 3 or not _DOOR_HOUSE.match(words[0]):
        return None
    types = [i for i in range(2, len(words)) if _DOOR_TYPE.match(words[i])]
    if not types:
        return None
    k = types[-1]
    after = words[k + 1:]
    if len(after) > 1 or (after and not _DOOR_COMPASS.match(after[0])):
        return None
    if not all(_DOOR_WORD.match(w) for w in words[1:]) \
            or not any(re.search(r'[A-Za-z]{2}', w) for w in words[1:k]):
        return None
    return re.sub(r'^\W+', '', ' '.join(words)).rstrip('.')


def store_door(line):
    """The store's address off the line under its name, or None. See
    STORE_DOOR for the shape and why each part is asked, store_door_cut for a
    door the card cut before its town, and store_door_town_cut for one cut
    just after its comma."""
    flat = WHITESPACE.sub(' ', line or '').strip()
    cut = store_door_town_cut(flat)
    if cut is not None:
        return cut
    m = STORE_DOOR.match(flat)
    if not m:
        return store_door_cut(line)
    street, town, tail = m.group(1), m.group(2), m.group(3) or ''
    # Asked here and not in the pattern: two runs of [^,] either side of the
    # letters backtrack against each other, n² on a long line with no comma.
    if not re.search(r'[A-Za-z]{2}', street) or len(re.findall(r'[A-Za-z]', town)) < 3:
        return None
    state = zip_ = None
    words = [w for w in tail.split(' ') if w]
    for i, w in enumerate(words):
        if _DOOR_ZIP.match(w) and zip_ is None:
            zip_ = w.rstrip('.')
        elif _DOOR_STATE.match(w) and state is None:
            state = w
        elif i == len(words) - 1 and _DOOR_CUT_ZIP.match(w) and zip_ is None:
            pass
        else:
            return None
    out = '%s, %s' % (street, town)
    rest = ' '.join(x for x in (state, zip_) if x)
    return out + (', ' + rest if rest else '')


# DOORDASH'S MAP LABEL. Above an offer card whose dropoff reads only "Customer
# dropoff", DoorDash's map names the customer's street in a white-on-black
# rounded label beside the route's end: "<n> <Name> Ave NE", "<n> <Name>
# Pkwy" — a house number and a street, and never a town (the owner, 27 Oct:
# "reading the doordash icons still doesnt seem to work if a best guess can be
# used for the map"). scan_pi.read_map_label crops those labels out of the map
# and hands each one's reading here.
#
# map_label / mapLabel: "<house number> <street words>[ <type>][ <quadrant>]",
# one line, or None. The number is digits (DC's slips fixed, at least one real
# digit, never 0 or a leading 0); the words are letters (or an ordinal, 14th);
# a type from STREET_SUFFIX, with "Or" for "Dr" and "P"/"PI" for "Pl" put back
# as the planner's are; a quadrant or a compass word last. A street with no
# type needs two words of three letters ("<Name> Approach"); one bare word is
# refused ("418 Fable" says nothing a search could hold). Refused outright:
# a time or money mark (":" "$" "(" ")" "+" "·" "•"), a word of the app's own
# (MAP_LABEL_JUNK: "Uber", "Decline", "Customer dropoff", "2 stops", "41 min",
# a route chip's "mi"), and the store itself — `store` is the card's store name
# and its door (pickup, pickupLine): a label naming those is the pickup's.
#
# `clipped`: the label ran into the screen's edge on its left, so the digits in
# front can be the tail of a longer number. The number is dropped and the
# street stands alone — the map searches it as a street, not a door.
#
# A GUESS FOR DRAWING ONLY. What this returns rides the offer line as
# `mapLabel`, and server.js keeps it as the offer's `dropoffGuess`: never the
# offer's `dropoff`, never a figure, never a pin, never a hold's end.
MAP_LABEL_JUNK = re.compile(
    r'^(?:uber|doordash|dasher|decline|accept|customer|dropoff|drop|pickup|pick|stops?|'
    r'min|mins|minutes|mi|miles|incl|tips?|guaranteed|orders?|deliver|total|toot)$',
    re.IGNORECASE | ASCII)
MAP_LABEL_MARKS = re.compile(r'[:$()+·•|@#%&*=<>\[\]{}]', ASCII)
_LABEL_NUMBER = re.compile(DC + r'{1,6}', ASCII)
_LABEL_WORD = re.compile(r"[A-Za-z][A-Za-z'.-]*|\d{1,3}(?:st|nd|rd|th)", re.IGNORECASE | ASCII)
_LABEL_DIR = re.compile(r'(?:N|S|E|W|NE|NW|SE|SW|North|South|East|West|'
                        r'Northeast|Northwest|Southeast|Southwest)\.?', re.IGNORECASE | ASCII)
_LABEL_TYPE = re.compile(r'(?:' + STREET_SUFFIX + r')\.?', re.IGNORECASE | ASCII)
MAP_LABEL_LONGEST = 48
# ...AND THE APP'S ELLIPSIS, AS THE READER READS IT. A label too long for its
# pill ends in DoorDash's ellipsis ("2900 <Name> Pkwy N…"), and tesseract
# reads that one character as "..." or ".." far more often than as "…": the
# owner's snap of 2 Nov 16:31, the reader's own box off the phone's map read
# "<n> <Name> <Name> Pkwy N...", and map_label refused it — "N..." is no
# quadrant, no type and no name word — while the same label with "…" gave the
# street. So a trailing run of two or more dots, spaced or not (". . ."), or
# a "…" with spaces or dots round it, is the truncation mark and is taken off
# exactly as "…" always was (the edge strip below took "…" as a mark). ONE
# dot stays: it is an abbreviation's ("Ave.", "N."), and two are never one.
# What is left is judged as before; a word the ellipsis cut ("Pk...") is
# still no type, and the label is refused for it as the "…" form is.
MAP_LABEL_CUT = re.compile(r'\s*(?:…|\.\s*\.)[\s.…]*$')
# ...AND NEVER THE STORE'S PRINTED DOOR, HOWEVER THE MAP SPELLS IT. The owner's
# snap of 7 Nov 21:34 ("It read the business address as it is a full address
# but the customer is usually just the number and street"): DoorDash's
# one-store card printed the store's door in full, "<n> <Name> Road Northwest,
# Solv…", and the customer's label on the map was "<n> <Name> Dr NW" — a house
# number and a street, abbreviated the way the map abbreviates, and no town.
# `store` was only ever compared word for word, so a label "<n> <Name> Rd NW"
# for a store printed "<n> <Name> Road Northwest" went through: the two spell
# the type and the quadrant differently. A label is the store's when its
# house number and its first street word are the store door's first two
# words (_label_same_door): a customer on the store's own street has another
# number, and a store with the customer's number on another street is not
# this card's. And a label that runs on past its street's type and quadrant —
# "<n> <Name> Road Northwest <Town>", a whole door with its town read off one
# line — is a full address, which DoorDash's customer label never is (a
# type, then a quadrant, then any word, in map_label). A comma, a ZIP and a two-letter state were refused
# already: a comma or a ZIP is no label word, and "GA" is two letters where a
# street with no type wants every word of three (cases.json mapLabels holds
# all three). Refusing costs a guess the map draws; taking it puts the
# customer's ≈ at the restaurant.


def _label_key(text):
    return ' '.join(re.findall(r'[a-z0-9]+', str(text or '').lower()))


def _label_same_door(number, first, store_key):
    """Whether a store's door (its _label_key) starts with this label's house
    number and first street word: the store's own door, however spelt."""
    words = store_key.split(' ')
    return bool(number) and len(words) > 1 and words[0] == number \
        and words[1] == (first or '').lower()


def map_label(text, clipped=False, store=None):
    """DoorDash's map label as "<n> <street>" (the street alone when
    `clipped`), or None. See MAP_LABEL_JUNK above for the rule."""
    flat = MAP_LABEL_CUT.sub('', normalize(text))
    flat = re.sub(r"^[^A-Za-z0-9]+|[^A-Za-z0-9.]+$", '', flat)
    if not flat or len(flat) > MAP_LABEL_LONGEST or MAP_LABEL_MARKS.search(flat):
        return None
    words = flat.split(' ')
    # An icon or the pill's rounded end read as one character in front.
    if len(words) > 1 and len(words[0]) == 1 and not words[0].isdigit() \
            and re.search(r'\d', words[1]):
        words = words[1:]
    number = None
    if _LABEL_NUMBER.fullmatch(words[0]) and re.search(r'\d', words[0]):
        number = fix_digits(words[0])
        words = words[1:]
    if not clipped and (number is None or not number.isdigit() or number[0] == '0'):
        return None
    if not words or len(words) > 6:
        return None
    if not all(_LABEL_WORD.fullmatch(w) for w in words) \
            or any(MAP_LABEL_JUNK.match(w.rstrip('.')) for w in words):
        return None
    # A type, then a quadrant, then more words: a town after the street, a
    # whole door's (MAP_LABEL_CUT's note above, the owner's snap of 7 Nov).
    if any(_LABEL_TYPE.fullmatch(words[i]) and _LABEL_DIR.fullmatch(words[i + 1])
           for i in range(len(words) - 2)):
        return None
    quadrant = None
    if len(words) > 1 and _LABEL_DIR.fullmatch(words[-1]):
        quadrant = words[-1].rstrip('.')
        if len(quadrant) <= 2:
            quadrant = quadrant.upper()
        words = words[:-1]
    # The planner's slips, asked of the street behind a house number as the
    # planner's are (they want a word in front of the name).
    street = _planner_or_slip(_planner_pl_slip('1 ' + ' '.join(words)))[2:]
    words = street.split(' ')
    typed = len(words) > 1 and _LABEL_TYPE.fullmatch(words[-1]) is not None
    names = words[:-1] if typed else words
    if typed:
        if not any(re.search(r'[A-Za-z]{2}', w) for w in names):
            return None
    elif len(names) < 2 or not all(re.search(r'[A-Za-z]{3}', w) for w in names):
        return None
    street = ' '.join(words + ([quadrant] if quadrant else []))
    line = street if clipped else '%s %s' % (number, street)
    key = _label_key(line)
    for s in ([store] if isinstance(store, str) else (store or [])):
        k = _label_key(s)
        if k and (k == key or k.startswith(key + ' ')
                  or (not clipped and _label_same_door(number, words[0], k))):
            return None
    return line


def find_stores(raw_text, doors=None):
    """The store names on DoorDash's stops card, in the order it lists them.

    Empty on every other card: it reads nothing unless a `N stops (X mi)` line
    is there to start from. A name is only kept once the street under it has
    been seen, so a line of map texture with no street after it is not a store.

    `doors`, when a list is passed, is filled beside the return value with each
    store's address (store_door) off the line DIRECTLY under its name, or None
    — the same out-parameter shape find_places' `whose` has. Directly: a chip
    line between them ("Pick up 2 orders") is skipped as it always was, and a
    street after one is not said to be the name's door.
    """
    lines = (raw_text or '').split('\n')
    at = next((i for i, l in enumerate(lines) if stops_line(l)), None)
    if at is None:
        return []
    out, pending, door_of = [], [], []
    # Whether the line before this one was the name's last line, for `doors`.
    under_name = False
    for line in lines[at + 1:]:
        # The patterns read the line spaced, the name is taken from it raw.
        # See _spaced.
        flat = _spaced(line)
        if STORE_END.search(flat):
            break
        if STORE_CHIP.search(flat):
            under_name = False
            continue
        if STORE_STREET.search(flat):
            if pending:
                # Raw, so the apostrophes are made one here: see APOSTROPHES.
                out.append(one_apostrophe(' '.join(pending))[:MAX_PLACE])
                door_of.append(store_door(line) if under_name else None)
            pending = []
            under_name = False
            continue
        name = _store_name(line)
        if not name:
            # A blank line is no line at all; anything else stands between.
            under_name = under_name and not _STORE_EDGES.sub('', line)
            continue
        # A name the card wrapped onto a second line — `Freddy's Frozen
        # Custard &` / `Steakburgers` — starts with a letter and no icon.
        if len(pending) == 1 and name == _STORE_EDGES.sub('', line):
            pending.append(name)
        else:
            pending = [name]
        under_name = True
    if doors is not None:
        doors[:] = door_of[:MAX_PLACES]
    return out[:MAX_PLACES]


def find_pickup(places, ends=None):
    """Where the job STARTS, or None when the card did not say.

    The mirror of find_dropoff and the weaker of the two, which is the right
    weighting: the driver does not take a second order whose pickup is far away
    in the first place, so this is for showing rather than for judging. A shop
    is what the card brackets.

    It used to end "when nothing is bracketed the first place is the pickup,
    because that is the order a card prints its journey in", and the stated
    reason was the thing that was wrong. The merged list is in the order the
    FRAMES arrived, not the order of the journey, so `places[0]` is whichever
    end some frame happened to read first. `ends` is the card's own statement
    of which end each name is — see place_ends — and it narrows this scan
    rather than replacing it.
    """
    # The card's layout narrows both scans below and replaces neither. Where it
    # said nothing — every card that is not the two-leg shape, which is most of
    # them — this reads exactly as it always did.
    #
    # The bracket rule is inside the narrowing rather than ahead of it, and row
    # 113 of the owner's week is why: `Margdon Rd & Velmi Ct, Wemanee YF Long
    # trip (45+ min)` ends in a bracket because UBER'S OWN BADGE is bracketed,
    # so PLACE_IS_A_SHOP called the destination a merchant and returned it out
    # of a list whose first entry was the real pickup. The bracket rule cannot
    # tell a badge from a branch address; the layout can, and did, on four
    # frames of eight.
    rest = [places[i] for i in range(len(places or []))
            if not _the_other_end(ends, i, 0)]
    for place in rest:
        if PLACE_IS_A_SHOP.search(place):
            return place
    if rest:
        return rest[0]
    # Every name on this card, the card printed against the SECOND leg: rows
    # 307 and 1149 of the owner's week, where the pickup never read at all.
    # There is no start here to give. Offering the nearest thing to one is what
    # put `S Vosk Dr SE, Pyrnel` into the append-only journal as where that job
    # began — and nothing is lost by refusing it, because find_dropoff is about
    # to store that same string at the end it belongs to. A gap the driver can
    # see beats a label they cannot check.
    #
    # `rest` is empty only when the layout SPOKE and named every entry an end,
    # never merely because the list is: `places or []` gives [] and `[None][0]`
    # gave None before, which this still returns.
    return None


def find_places(text, legs, lines, whose=None):
    """Where the job goes, as the card writes it. Never invented.

    `whose`, when a list is passed, is filled beside the return value with the
    leg each place was found against - an index into `legs`, or None for one
    found against the Pickup or Deliver-by label. Same shape as find_pay's
    `_where` and for the same reason: the caller that needs to know where a
    place sat gets this pass's own answer rather than a second search that
    could disagree with it. See laid_out_approach, which is the rule it feeds.

    `lines` is where the reader began each line, as offsets into `text` — see
    line_starts. Required: its one caller, parse(), always has them, and a
    default for a caller that does not exist was a branch no input reached.

    Three anchors, each something the card prints. What follows "Pickup" on a
    delivery card is the merchant; what follows a deadline is the merchant on
    a DoorDash card, and both ends of the job on the Uber card whose deadline
    line carries its distance; what follows a leg's distance is the address
    for that leg. "Two anchors only" is what this said, while the deadline
    had been one since DoorDash cards were first read. Anything that does not
    sit against one of them is left alone — a journal full of half-read map
    furniture would be worse than one that cannot be searched by where an
    offer went.
    """
    out = []
    found_on = []

    def keep(value, leg=None):
        value = symbol_runs_out(trim_place(value))
        if len(value) < 3 or len(value) > MAX_PLACE:
            return
        if _closes_what_it_never_opened(value):
            return
        if not re.search(r'[A-Za-z]{2}', value):
            return
        if value.lower() not in [v.lower() for v in out]:
            out.append(value)
            found_on.append(leg)

    for m in PICKUP.finditer(text):
        if PICKUP_NOT_A_LABEL.search(text[max(0, m.start() - 14):m.start()]):
            continue
        keep(m.group(1))
        break

    # A delivery card without a "Pickup" label puts the merchant straight after
    # the deadline: "Deliver by 6:39 PM / Cherry Cricket / 4 items 0.6 mi". The
    # deadline is the anchor; the name ends where the figures begin.
    #
    # Not where the deadline line carries the distance — Uber's "Est. delivery
    # 4:15 PM • 8.6 mi" — because that card's places follow its line the way a
    # total leg's do, and are read as a tail below. Read here as well, the
    # merchant's branch is cut at its first digit and "Dave's Hot Chicken" is
    # stored as a third place beside the two the tail finds.
    d = DELIVER_BY.search(text)
    if d and d.group(4) is None:
        after = text[d.end():d.end() + 60]
        after = re.split(r'\d|\b(?:accept|decline|pickup|customer|dropoff)\b',
                         after, maxsplit=1, flags=re.IGNORECASE | ASCII)[0]
        keep(after)

    def ends_at_town(value):
        """`value` up to its town. See PLACE_ENDS_AT_TOWN.

        Where the town did not follow the comma, the scraps between them come
        out first (_town_past_scraps) and the rule is asked again; where it
        still finds no town, `value` is returned as it came.

        A second name is kept unless the reader began a line with it and that
        line is not address-shaped. Asked of the reader's lines rather than by
        searching for `value` in the text: a line start counts only where the
        town's FIRST name and a space sit right before it and the second name
        right after. Any line beginning with the name would not do — the
        merchant's line can begin with it (`City Barbeque (Plumleigh City)`
        over `…, Plumleigh City`), and the town would lose a name it printed
        on one line. A line start where the town does not sit asks nothing, so
        a town the text spells differently keeps both names, which is what this
        did before it asked.
        """
        m = PLACE_ENDS_AT_TOWN.match(value)
        if not m:
            m = PLACE_ENDS_AT_TOWN.match(_town_past_scraps(value))
            if not m:
                return value
            value = m.string
        town = value[value.rindex(',', 0, m.end(1)):m.end()]
        # Only an address that has already reached a town, by the parser's own
        # rule for one, PLACE_TOWN — three letters or more. Row 304 of the
        # owner's week reads `Ridgewood Dr & Stillwood Ct, Dy` / `Marrowick 7`:
        # `Dy` is the icon row and `Marrowick`, on the next line, is the town.
        if m.group(2) and PLACE_TOWN.match(town):
            first, name = town[1:].split()[0], m.group(3)
            for n, at in enumerate(lines):
                if text[at - len(first) - 1:at + len(name)] != first + ' ' + name:
                    continue
                below = lines[n + 1] if n + 1 < len(lines) else len(text)
                if not looks_like_a_place(text[at:below]):
                    return m.group(1)
        return m.group(0)

    # The tail of each leg, up to whatever comes next.
    #
    # 130 characters rather than 80. On the single-total delivery card the tail
    # holds the merchant AND the address, and 80 cut the town off the end of the
    # one that matters: "Triple Branches Ln & Tamarack Ct. Dor". The window can
    # afford it now that the tail is split rather than stored whole.
    #
    # ...and the tail of the deadline line, on the card that prints its
    # distance there. `Est. delivery 4:15 PM • 8.6 mi` stands where `27 min
    # (7.3 mi) total` stands on every other Early look card, and the merchant
    # and the destination follow it in the same order, so they are read by the
    # same code from the end of that line rather than by a second rule for one
    # card. No leg, so no index: `whose` records None, as it does for a place
    # off the Pickup label.
    tails = []
    for i, leg in enumerate(legs):
        start = leg.get('end')
        if start is None:
            continue
        stop = legs[i + 1].get('start') if i + 1 < len(legs) else len(text)
        tails.append((start, stop, i))
    if d and d.group(4) is not None:
        tails.append((d.end(), len(text), None))
    for start, stop, i in tails:
        tail = text[start:stop][:130]
        # Cut at the first thing that is plainly not part of an address.
        tail = re.split(r'\b(?:accept|decline|verified|exclusive|guaranteed'
                        r'|add\s+to\s+route|\d+\s*mi\b)', tail,
                        maxsplit=1, flags=re.IGNORECASE | ASCII)[0]
        # Trimmed before it is judged, not after. The test asks whether this is
        # an address, and the thing to ask it about is the string that would be
        # stored — `1 min ~ 4 . mins | . = | i oO < * ~~ agama ae ae; i Old
        # Mountain Rd NW, Tellmoor` passes on the address buried at the end of
        # it and then goes into the journal sludge and all.
        # A pipe with an address after it is two places, not one. The card's
        # own dividers and its icon row both come back as pipes, so `trim_place`
        # cuts at the first one — and everything past it went with it.
        #
        # The JavaScript port has always split here and this one never did,
        # which is the two readers disagreeing about the same card: on 21 of one
        # shift's 309 the phone stored a dropoff the rig did not. Neither corpus
        # case reached it, because a pipe is what a camera makes of a line and
        # no hand-written fixture had one.
        pieces = [tail]
        bar = _divider_bar(tail)
        if bar >= 0 and looks_like_a_place(trim_place(tail[bar + 1:])):
            pieces = [tail[:bar], tail[bar + 1:]]
        for piece in pieces:
            piece = trim_place(piece)
            # Two places in one piece, when the card wrote them that way. The
            # merchant is kept without asking looks_like_a_place: "Rick's
            # Hotwings (Tellmoor)" names no street and no town, so that test
            # refuses it, and it is still exactly where the driver goes first.
            # The bracketed branch is the card vouching for it.
            pair = PLACE_MERCHANT.match(piece)
            if pair:
                keep(pair.group(1), i)
                drop = ends_at_town(trim_place(pair.group(2)))
                if looks_like_a_place(drop):
                    keep(drop, i)
                continue
            # Too long to store whole, and the reason it is too long is that
            # it holds BOTH ends of the job with no bracket between them.
            #
            # This was a silent drop: `keep` refuses anything over 60
            # characters, so `Smash Hit Burgers - Tellmoor Ashgood Rd &
            # Monarch Dr, Harrowen` — sixty-one — went in the bin with the
            # merchant, the junction and the town in it, and the card stored
            # no place at all. On the driver's own 272 that happened 15 times.
            # The cap is right: a journal full of half-read map furniture is
            # worse than one that cannot be searched. What was wrong is
            # throwing away a piece the parser's own test had just called a
            # place, and saying nothing.
            #
            # Only when the piece is over the cap. Under it the piece is
            # stored whole, which is what every corpus case expects and what
            # the driver has been reading for months.
            if len(trim_place(piece)) > MAX_PLACE and looks_like_a_place(piece):
                seams = list(PLACE_JUNCTION_AT.finditer(piece))
                # Exactly one, or the parser does not know which ampersand is
                # the seam and does not guess.
                #
                # Two junctions means either the merchant's own name has an
                # ampersand in it — `Freddy's Frozen Custard & Steakburgers
                # Holby Place Dr NW & Marlestock Pl NW, Ivyhame`, where
                # splitting at either one puts half a street name on the wrong
                # side — or the 130-character window above cut through a
                # merchant's bracket and left its back end here: `NW &
                # Talletts Lake Blvd) Fenmarrow Dr & Tallwick Dr, Harrowen`,
                # off `Jersey Mike's Subs (W Tallett Pkwy NW & Talletts Lake
                # Blvd)`.
                #
                # That second one is why refusing is not merely cautious. The
                # destination in it is perfectly good, and keeping only that
                # is still WRONG: it goes into the list ahead of the merchant
                # a later leg finds, find_pickup takes the first place and
                # find_dropoff takes what is left, and the card comes out
                # saying the job ENDED at Jersey Mike's, which is where it
                # began. A missing dropoff is a gap; that is a wrong answer,
                # and this parser may produce the first and not the second.
                if len(seams) == 1:
                    at = seams[0].start()
                    shop = trim_place(piece[:at])
                    drop = ends_at_town(trim_place(piece[at:]))
                    # Neither half is judged here and neither needs to be.
                    # `keep` already refuses anything too short, too long or
                    # with no letters in it, and a piece that begins at a
                    # junction match begins with a capitalised street word and
                    # holds an ampersand — so asking looks_like_a_place about
                    # it was a test no input could fail. That is worse than no
                    # test: it reads like a guard and guards nothing.
                    #
                    # The merchant is kept unasked for the same reason the
                    # bracketed branch keeps it: "Smash Hit Burgers" names no
                    # street and no town, and it is still where the driver
                    # goes first.
                    if shop:
                        keep(shop, i)
                    keep(drop, i)
                    continue
            piece = ends_at_town(piece)
            if looks_like_a_place(piece):
                keep(piece, i)

    if whose is not None:
        whose[:] = found_on[:MAX_PLACES]
    return out[:MAX_PLACES]


def a_card_above(legs, top):
    """Whether a card printed ABOVE the only payout in shot is in the frame too.

    one_card and card_span drew a boundary only between two payouts, so a frame
    with ONE payout in shot was always one card. Uber Eats' list breaks that: it
    crops the upper card's payout off the top of the frame and leaves its leg,
    its merchant and its destination in shot above the next card's payout. Row
    908 of the owner's week, both frames:

        15 min (5.4 mi) total                <- the upper card, payout cropped
        Little Caesars (3372 Belvan Rd)
        Carrowdene Overlook & Carrowdene Pl, Harrowen
        $11.06                               <- the only payout in shot
        Includes expected tip
        25 min (8.1 mi) total                <- this card
        American Deli (Harrowen, GA)

    Both totals were summed onto the $11.06 and the neighbour's merchant was
    published as the pickup: 40 min / 13.5 mi, $10.52/hr, Little Caesars —
    whole, no doubt, into the append-only journal — where the card on screen is
    25 min / 8.1 mi, $20.71/hr, American Deli. Row 450 is the same crop reached
    another way: the upper card's `24 min (3.6 mi) total` is the only TOTAL on
    the frame, so `used = totals or legs` priced the $16 card on its
    neighbour's leg alone and threw its own `15 min (5.6 mi)` away — $37.30/hr,
    whole and spoken. That leg is only the drive to the rider (the $16 card is
    a ride cut off by the frame after its first leg), so the card is not
    $57.28/hr either: see half_a_ride, which withholds it.

    A `total` above the payout, and a leg of the card's own below it, is the
    test. A total is a whole journey, and a card prints its payout before its
    journey, so a total above the payout belongs to something printed earlier.
    It has to be a TOTAL. An unlabelled leg above a lone payout is on the
    corpus's route-planner screen ("50 min $ 50 min $120 5 min (2.3 mi)") and on
    two of the week's rows as a map ETA; cutting there took the route planner
    from a doubt on the screen itself to a doubt at $1,431.72/hr over five
    minutes. And there has to be a leg below: with every leg above the payout
    there is nothing of this card's to keep, and the reading stays as it was.
    On the week this fires on 4 frames, rows 450 and 908, and on no other.
    """
    return (any(l['start'] < top and l['isTotal'] for l in legs)
            and any(l['start'] > top for l in legs))


def one_card(legs, where):
    """The legs belonging to the headline payout, and nothing below it.

    Uber's Trip Radar screen is a LIST of offers: the top of the next card
    shows under the first, and its legs read exactly like more legs of this
    one. Nothing in the grammar of a leg says which card it came off, so they
    were summed together.

    Measured on this driver's own export, row 227 — real frames, no damage:

        $22.03 ... 12 min (6.6 mi) ... 23 mins (13.1 mi) ...
        $16.08 ... 2 19 min (12.8 mi)          <- a SECOND offer

    find_pay takes the largest figure, so the payout stayed $22.03 while the
    minutes and miles grew by a leg off the $16.08 card: 35 min / 19.7 mi read
    as 54 min / 32.5 mi, published as PASS $13.64/hr with no doubt and spoken
    aloud. The card in front of the driver was worth about $27.63/hr net — an
    ACCEPT against their target. They declined a job that cleared their line,
    and nothing anywhere said why.

    The boundary is the next headline. A card's own legs sit after its payout
    and before the next card's, so that is what is kept. `where` is every
    headline find_pay found, in the order they appear, so this asks the same
    question find_pay asked rather than a second version of it. With one
    headline in shot the frame is one card unless a card above it left its
    total behind — see a_card_above.

    Returns the legs and nothing else, the same as the browser's oneCard. It
    used to return whether anything was cut as well, documented as the signal
    that "the reading is not whole and the rig should keep looking". parse(),
    its only caller, bound it to `_spilled` and never read it; is_whole() never
    saw it; the browser port never had it. So the paragraph described a
    wholeness check that did not exist, on the function whose early return let
    a two-card frame through as whole. Measured over the real week's 5,491
    frames, it was set on 13, and all 13 were already not whole for another
    reason — 10 left with no legs at all, 3 with one unlabelled leg — so wiring
    it up would have been a check no frame could fail. Deleted rather than
    ported, and the `text` argument with it, which the body never read.
    """
    if not where:
        return legs
    if len(where) < 2:
        # One payout in shot is one card, unless a card above it left its
        # total in the frame. See a_card_above.
        if not a_card_above(legs, where[0][1]):
            return legs
        return [l for l in legs if l['start'] > where[0][1]]
    starts = [at for _v, at in where]
    # The headline this reading is priced on, which find_pay chose by size
    # rather than by position — so it is not always the first one on screen.
    top = max(where, key=lambda pair: pair[0])[1]
    after = [at for at in starts if at > top]
    edge = min(after) if after else None
    return [l for l in legs
            if l['start'] > top and (edge is None or l['start'] < edge)]


def card_span(where, legs=()):
    """Where the chosen card's own words are, or None if there is only one card.

    One payout in shot is one card, except where a_card_above sees the crop of
    the card above it; then the card starts at its payout.

    THE LEGS WERE BOUNDED AND NOTHING ELSE WAS. one_card above trims the legs to
    the chosen headline's card and every other field went on reading the whole
    frame — the deadline, the lone distance, the item count, and the Pickup
    anchor that names the merchant. Measured on two real card shapes printed on
    one frame:

        top card alone      $8.00   0.6 mi   4 items   ->  $50.85/hr  go
        bottom card alone   $14.00  9.4 mi   12 items  ->   $9.81/hr  no
        both on one frame   $14.00  0.6 mi   4 items   ->  $90.85/hr  go

    The pay came off the card that was chosen and the distance off the card that
    was not. A $9.81/hr pass published as a green $90.85/hr accept, spoken,
    is_whole() so the rig stops resampling, and written to the journal — which
    cannot be regenerated — carrying the wrong card's distance, deadline, item
    count and merchant. On this driver's own export, 30 of 272 cards come on a
    frame with two payout-sized amounts.

    BETWEEN THE PAYOUTS EITHER SIDE, and that is the whole rule. It has to work
    for both layouts in the corpus, which print their figures on opposite sides
    of the money:

        payout last   "Deliver by 6:39 PM  Cherry Cricket  4 items  0.6 mi  $8.00"
        payout first  "$41.11 Guaranteed (incl. tips)  9.8 mi  Deliver by 7:15 PM"

    A span anchored on the chosen payout itself is right for one and points at
    the neighbour's fields for the other. The gap between the two NEIGHBOURING
    payouts contains exactly one payout — the chosen one — and whichever side
    its own fields are printed on, so it is right for both without having to
    work out which platform drew the card.

    The legs keep one_card's narrower rule. Legs exist only on the Uber layout,
    which prints them after the money, so "after this payout and before the
    next" is the honest bound for them and two corpus cases pin it.

    ...AND THE NEIGHBOUR-TO-NEIGHBOUR GAP WAS NOT RIGHT FOR BOTH. On the
    payout-first layout, when find_pay chose the LOWER card (the larger
    payout), the gap ran from the upper card's payout, so every field the
    upper card prints after its money sat inside this card's span. An Uber
    Eats card over a better-paid ride card, the window cutting the ride after
    its first time (invented, shaped like row 410):

        $6.53  Includes expected tip  36 min (7.9 mi) total  ...
        $24.05 * 4.91  Verified  14 min                     <- frame ends

    one_card trimmed the legs to `14 min`, and the lone distance then took
    the Eats card's `(7.9 mi)`: $24.05 over 14 min and 7.9 mi, whole, green,
    $92.91/hr, spoken and journalled. The Eats card's `6 items` leaked the
    same way into a fully read ride under it (nine minutes of shopping). So
    where the chosen headline has legs of its own after it — one_card kept
    some, which is the payout-first layout — the card starts just after the
    other card's last leg above its payout. Not AT the payout, as the first
    version of this did: the card's own `+ ` (an add-on) and `Boost +$3.00`
    are printed over its headline, and starting at the money blanked both on
    every two-payout frame. The gap stays for a card with no legs after it,
    the payout-last delivery card it was written for, and for one with no
    other card's leg above it.
    """
    if len(where) < 2:
        # ...and the one-payout crop, where the card above has no payout in
        # shot to bound it. Its words sit before this payout, so this card
        # starts AT the payout: legs exist only on the Uber layout, which
        # prints the money first. The merchant does not need this — find_places
        # reads a place off a leg, and one_card has already cut the upper
        # card's leg — but everything read off `mine` does. An Uber Eats card
        # prints its item count above its leg, so the cropped card's `6 items`
        # sits above this payout, and without this span it was read as this
        # card's: nine minutes of shopping at 90s an item, $20.71/hr priced as
        # $15.23/hr. See a_card_above.
        if where and a_card_above(legs, where[0][1]):
            return (where[0][1], None)
        return None
    starts = [at for _v, at in where]
    top = max(where, key=lambda pair: pair[0])[1]
    before = [at for at in starts if at < top]
    after = [at for at in starts if at > top]
    edge = min(after) if after else None
    lo = max(before) if before else 0
    # The legs one_card keeps, asked the same way: after this payout and
    # before the next. Any at all and this is the money-first layout, and the
    # card starts just after the last leg that ends before its payout: the
    # other card's journey, with its `6 items` above it. NOT at the payout
    # itself. That blanked this card's own words printed over its headline,
    # the `+ ` that makes it an add-on and Uber's `Boost +$3.00` chip, on
    # every frame with two payouts, the upper card chosen too, where nothing
    # of another card sits before it: `+ $9.50 … $4.20` read addon False and
    # `Boost +$3.00 $14.48 … $6.53` boost None in both ports. A payout with
    # no leg before it keeps the gap, which on the upper card is 0.
    #
    # The leg has to be another card's, as a_card_above asks it: one after
    # the previous payout (that card printed its money first), or a total
    # (a whole journey above a payout belongs to something printed earlier).
    # A bare `12 min` over an upper payout with nothing before it is no such
    # leg: on `… 4 items 0.6 mi 12 min $14.00 … 12 items 9.4 mi 25 min $8.00`
    # starting after it gave the $14.00 the lower card's 9.4 mi and 12 items,
    # where the gap reads its own 0.6 and 4.
    if any(l['start'] > top and (edge is None or l['start'] < edge)
           for l in legs):
        lo = max([lo] + [l['end'] for l in legs
                         if l['end'] <= top
                         and ((before and l['start'] > max(before))
                              or l['isTotal'])])
    return (lo, edge)


def half_a_ride(used, where, legs, miles=None):
    """True when this card shares the frame with another and its journey is one
    bare leg — the first leg of a ride, whose second is off the bottom edge.

    `used` is the legs the reading is priced on, `where` find_pay's headlines
    and `legs` every leg the frame read, the pair a_card_above is asked of.

    A list on the phone is photographed through a window, and a window cuts
    cards at BOTH edges. a_card_above is the top edge; this is the bottom. On
    the owner's week two rows put a ride card under an Uber Eats card:

        row 410   $6.53 ... 36 min (7.9 mi) total  Jason's Deli ...
                  $24.05  * 4.91  Verified  14 min (3.7 mi)      <- frame ends
        row 450   ... 24 min (3.6 mi) total  Main Street Eats Burgers ...
                  $16  * 4.97  Verified  15 min (5.6 mi)
                  Crestvale Rd & Crestvale Rd NW, Tellmoor       <- frame ends

    A ride card prints the drive to the rider, the rider's corner, then the
    trip and the destination (see laid_out_approach), so each of these is the
    approach alone: $98.31/hr and $57.28/hr over the minutes it takes to reach
    the rider. They were withheld only by accident — the Eats card's `total`
    bracket read as a leg of THIS card that lost its minutes, which is the
    mistake shortATime is no longer asked in a way that makes — and would have
    gone out whole, spoken and green without this.

    So it is answered as a leg the reading could not time and whose distance
    it does not know: shortATime with no untimedMiles, which is the refusal
    most_of_the_journey_missing already gives a missing piece of unknown size.
    The rig keeps looking, and a frame scrolled far enough to show the second
    leg reads two legs and clears it. Not asked of:

      - a total, which is the whole journey in one line (row 908's card);
      - a distance printed BEFORE its time, `8.3 mi + 36 min`, which is
        DoorDash's summary of a whole job, and whose two-card frames the
        corpus holds;
      - a frame holding one card. One bare leg on a lone ride card is the same
        question and is not answered here: on the week it is the approach of
        rows 444 and 805 on frames where the trip leg did not read, and it is
        also the Eats card whose `total` did not read (`tota`, `te al`) on
        seven frames of six rows, every one a whole job. Telling those
        apart is a question for the whole reader.

    On the week this fires on 4 frames, rows 410 and 450, and on no other.

    ...and the same ride cut one token sooner: `14 min` with its bracket
    below the edge, or `22 min (` with the distance unread. Such a leg has
    no milesAfter, so it was not asked, and with the upper card's distance
    lent to it (see card_span) it went out whole and green. A bare leg —
    not a total, not labelled — with no distance anywhere on the card
    (`miles`, the reading's, None) on a listed frame is the same half a
    ride. A distance the card printed elsewhere (DoorDash's lone `2.4 mi`
    beside a `20 min` whose lead was lost) leaves it alone: that card
    printed its whole job.
    """
    listed = len(where) >= 2 or bool(where and a_card_above(legs, where[0][1]))
    if not (listed and len(used) == 1 and not used[0]['isTotal']):
        return False
    if used[0]['milesAfter']:
        return True
    return (miles is None and used[0]['miles'] is None
            and not used[0].get('labelled'))


def only_card(text, span):
    """`text` with everything outside the chosen card blanked out.

    Blanked rather than sliced, so every index into this string is still an
    index into the original. Several rules downstream compare positions — legs
    against the headline, places against the leg that lent them — and a slice
    would silently move all of them.

    Blanked to spaces and nothing else. This used to keep newlines, on the
    stated grounds that "line shape is structure: the item count and the Pickup
    anchor are both read off line starts". Both halves of that were false.
    parse() is the only caller and hands in normalize(raw_text), whose
    whitespace rule has already collapsed every newline to a space — so there
    was never a newline here to keep — and neither ITEMS nor PICKUP is anchored
    to a line start: they use \b and $, and nothing in this file compiles with
    re.M. Measured over 5,805 real and corpus texts, the arm was taken 0 times.
    """
    if not span:
        return text
    lo, hi = span
    hi = len(text) if hi is None else hi

    def blank(part):
        return ' ' * len(part)

    # The blanks BEFORE the card stay — they are what hold every index in
    # place. The ones after are dropped, because several anchors need a real
    # end to match against and a tail of spaces is not one: `Pickup Papa Johns
    # Store 3317` followed by forty blanks matched nothing at all, so a card
    # whose merchant was the last thing on it lost the merchant. Nothing after
    # the card can move an index inside it.
    return blank(text[:lo]) + text[lo:hi].rstrip()


def parse(raw_text):
    text = normalize(raw_text)
    legs = find_legs(text)
    _where = []
    # Asked once. The legs need the candidate positions and the reading
    # needs the amount, and they must be the same answer — two calls would
    # be two chances for them to disagree about which figure is the
    # headline, which is the whole thing this boundary rests on.
    _labelled = []
    _pointed = []
    pay = find_pay(text, _where, labelled=_labelled, pointed=_pointed)
    # card_span asks a_card_above the question one_card asks, and it has to be
    # asked of the same legs — one_card's answer has the upper card's leg cut.
    found_legs = legs
    legs = one_card(legs, _where)
    # ...and the same boundary for every other field the card states. See
    # card_span: the legs were bounded and the distance, the deadline, the item
    # count and the merchant were not, so a frame holding two cards priced one
    # of them and described the other.
    mine = only_card(text, card_span(_where, found_legs))

    totals = [l for l in legs if l['isTotal']]
    used = totals or legs

    minutes = None
    miles = None
    had_decimal = False
    corrected_leg = False
    for leg in used:
        minutes = (minutes or 0) + leg['minutes']
        if leg['miles'] is not None:
            miles = (miles or 0) + leg['miles']
            if leg['hadDecimal']:
                had_decimal = True
            if leg.get('corrected'):
                corrected_leg = True

    # A card gives distances to one decimal place, so a sum of them has one
    # decimal place. Binary floating point disagrees: 3.5 + 6.1 is
    # 9.600000000000001, and that went into the journal, into the CSV export and
    # into anything reading either. Rounded here rather than at each display, so
    # the stored number and the shown number are the same number.
    if miles is not None:
        miles = round2(miles)
    corrected = corrected_leg
    uncertain = False

    m = ITEMS.search(mine)
    items = to_number(m.group(1)) if m else None
    if items is not None and not (0 <= items <= 200):
        items = None
    m = STOPS_COUNT.search(mine)
    stops = int(m.group(1)) if m else None


    # A delivery card states no duration and puts its distance on its own, so
    # neither reaches the sum above.
    #
    # "Consulted only when the legs found nothing" is what this used to say, and
    # `not used` is not that test. The commonest card this driver is shown reads
    #
    #     $7.20 Guaranteed (incl. tips) 2.4 mi + 20 min @ Pickup McDonald's
    #
    # where the distance and the time are two halves of ONE line, not a journey
    # leg. The "20 min" half is picked up as a minutes-only leg, `used` is
    # therefore truthy, and the "2.4 mi" sitting four characters away is thrown
    # out. On the driver's own 309-card export that happened 37 times — 12% of
    # every offer read — and all 37 for this one reason. No distance means no
    # mileage charged, which means the panel showed a ceiling as if it were a
    # rate: the exact failure the uncosted cap exists to contain, arriving
    # through the door the cap cannot see.
    #
    # The right test is the one `legs_short_a_distance` already uses. A leg is
    # part of the journey if it states a distance or the card labelled it one;
    # an unlabelled minutes-only token was never a leg. So a lone distance is
    # consulted when nothing that travels was found, which still leaves a real
    # ride card alone — its legs carry distances — and still refuses to hand a
    # stray number to a LABELLED leg that lost its own, because that is damage
    # and `short_a_leg` is already saying so.
    deadline = find_deadline(mine)
    travelled = [l for l in used
                 if l['miles'] is not None or l.get('labelled')]
    if miles is None and not travelled:
        # ...and never a distance inside a leg one_card cut off: that is the
        # other card's journey, whatever span `mine` was given. card_span
        # now starts a money-first card just after the other card's leg,
        # which keeps the upper card's `(7.9 mi)` out of reach on row 410's
        # shape; this holds the same line where a span still reaches a
        # neighbour's leg. A leg this
        # card kept is not asked: "l.S mi + 25 min" is one leg whose lead
        # did not read, and its distance is exactly what this branch is for.
        cut = [l for l in found_legs if l not in legs]
        lone = next((one for one in LONE_MILES.finditer(mine)
                     if not any(l['start'] <= one.start(1) < l['end']
                                for l in cut)), None)
        # "4, Smi ~ fast charger" is on a real card, and S reads as 5. A lone
        # distance is already the least anchored number the parser takes; one
        # spelled entirely in stand-ins is not anchored at all.
        #
        # ...unless it printed a decimal point, which is structure the badge
        # does not have. The badge shapes are bare — "Smi", "Lmi", "Imi" — while
        # a real distance on this card reads "l.S" or "ll.l", and a "1" lost to
        # an l or an I is this OCR's commonest single confusion. Without this
        # clause the card has NO distance, so no mileage is charged, and the
        # rate goes UP while the verdict is capped: "l.S mi + 25 min" on a
        # $12.50 offer published $30.00/hr CLOSE CALL where the truth is 1.5
        # miles and a $28.92/hr ACCEPT. That is a guard failing in both
        # directions at once — clipping a real green light and inflating the
        # number it clips it to — which is exactly what the same rule refuses
        # to do to a leg's distance a few hundred lines up.
        if lone and (HAS_DIGIT.search(lone.group(1))
                     or LONE_DECIMAL.search(lone.group(1))):
            v = to_number(lone.group(1))
            if v is not None and 0 < v <= 500:
                miles = round2(v)
                # Whether the token carried a decimal point, which is the one
                # thing recover_decimal needs to know and the one thing that is
                # lost the moment the string becomes a float. A card printing
                # "10.0 mi" and one printing "10 mi" arrive here identical.
                had_decimal = bool(LONE_DECIMAL.search(lone.group(1)))

    # The distance is checked HERE, below the lone-distance branch, and not
    # above it where this call used to sit.
    #
    # Above it, the check ran while `miles` was still None on every card whose
    # distance the legs did not carry — the delivery card that prints
    # "8.0 mi + 25 min", where the "25 min" half is a minutes-only leg and the
    # distance arrives from LONE_MILES four lines below. So the distance was set
    # after the last check that could have looked at it, and then stamped
    # `milesChecked: True`, whose own comment claims check_distance has already
    # run against the legs' own minutes. It had not. That flag is also what
    # gates rate()'s recovery re-check, so the false stamp closed the second
    # door as well.
    #
    # 140 of the 604 cards on file take that path. Five of them are damaged, and
    # they were being published at 98, 117, 157, 196 and 2220 mph — three at a
    # NEGATIVE dollars per hour, because the phantom distance ate the fare as
    # mileage cost. "+21 min (+55 mi) total" is a real Applebee's run: 157 mph,
    # -$26.89/hr and refused as doubtful, where the truth is 5.5 miles and
    # $15.54/hr.
    #
    # Nothing else moves. check_distance never returns None, so `miles is None`
    # in the branch above is unchanged by the motion, and every card whose
    # distance came from a leg gets the identical answer — measured on all 604
    # clean, and again with the decimal stripped from all 424 leg-borne texts:
    # zero differences either time.
    miles, checked_corrected, checked_uncertain = check_distance(
        minutes, miles, had_decimal)
    corrected = corrected or checked_corrected
    uncertain = uncertain or checked_uncertain

    # Asked HERE, below the lone-distance branch and below check_distance, not
    # up beside the leg sum where it used to sit. The single-leg clause turns on
    # whether the reading ended up with a distance from anywhere, and up there
    # the answer is only "did the legs carry one" — which on an "Add a delivery"
    # card is No a few lines before the lone branch makes it Yes. Asked early,
    # the rule would doubt every one of those cards for a distance it was about
    # to recover correctly. The multi-leg branch does not look at `miles` at all,
    # so nothing else moves.
    short_a_leg = legs_short_a_distance(used, miles)
    uncertain = uncertain or short_a_leg
    # ...and a distance whose point was lost under the speed line. See
    # find_legs' point_lost: the miles stay as read, uncharged.
    uncertain = uncertain or distance_point_lost(used)

    _whose = []
    # The reader's own line breaks go with it, as offsets into `text` — which
    # are offsets into `mine` too, because only_card blanks rather than slices.
    places = find_places(mine, legs, line_starts(raw_text), _whose)
    # A corner's or a door's quadrant read with a slip of its W: QUADRANT_SLIP.
    places = [quadrant_slip(p) for p in places]
    # Which end of the job the card printed each name against, from this same
    # pass's record of where they sat. Asked before the two ends, because it is
    # what decides them when the card stated it.
    ends = place_ends(legs, places, _whose)
    # DoorDash's stops card names its stores itself, and they are all the
    # pickup end: "Multiple dropoffs" prints no customer, so without the ends
    # the second store would be offered as the destination. See find_stores.
    doors = []
    stores = find_stores(raw_text, doors)
    if stores:
        places, ends = stores, [0] * len(stores)
    else:
        # ...and on Uber's delivery card a corner is the end, never the start.
        ends = corner_ends(places, ends, bool(totals))
    pickup = find_pickup(places, ends)
    dropoff = find_dropoff(places, text, ends)
    # ...and that store's door, when the card printed it under the name. Only
    # ever the PICKUP's: every store on this card is the pickup end (above),
    # and the door is found beside the store and nowhere else, so it cannot
    # become the dropoff — find_dropoff never sees it. See STORE_DOOR.
    pickup_line = (doors[stores.index(pickup)]
                   if stores and pickup in stores else None)
    # How the card ends its list: one customer and how many orders, or how
    # many customers. See dropoff_shape.
    dropoffs, dropoff_orders = dropoff_shape(mine)
    # The card can name its approach leg in words or by where it printed the
    # pickup, and this is the second one. Written onto the leg rather than
    # handed to to_pickup, so that the one rule that decides keeps deciding and
    # so that the flag travels: `legDetail` carries it to the accumulator, which
    # ORs it across the window exactly as it already ORs a lost "away" - see
    # the comment on `slot['isApproach']` there. A frame whose crop cut off the
    # dropoff must not un-say a split a clearer frame already read.
    _laid_out = laid_out_approach(legs, places, _whose, pickup, dropoff)
    if _laid_out is not None:
        # In place, because `used` is these same dicts whenever this fires -
        # the clause above refuses every card with a `total` leg, and `used` is
        # only ever a different list when there is one.
        legs[_laid_out]['isApproach'] = True
    approach = to_pickup(used)
    return {
        'pay': pay,
        # Whether that payout is the figure the card prints over its label (or
        # before the rider's star): see find_pay's `labelled`.
        'payLabelled': bool(pay is not None and _labelled and _labelled[0]),
        # ...and whether it was read with its decimal point and cents in the
        # figure itself: see find_pay's `pointed`. A label of the READ, not of
        # the card: "$7.10" and "$710" are one card read twice, and only this
        # says which of the two kept the point (accumulate.point_lost).
        'payPoint': bool(pay is not None and _pointed and _pointed[0]),
        'minutes': minutes,
        'miles': miles,
        # Minutes since midnight, not a duration: converting one to the other
        # needs to know the time, and a parser that reads the clock cannot be
        # checked against a fixed corpus. rate() does the subtraction.
        'deliverBy': deadline,
        # Where it goes, for finding this offer again months later. Empty
        # unless the card actually printed something anchored enough to trust.
        'places': places,
        # The two ends, named. `places` is what the card said and is what the
        # journal and the offers page show; these say which of them is which,
        # so a second offer can be judged against the one already in the car.
        # See find_dropoff, which is the half that decides.
        'pickup': pickup,
        'dropoff': dropoff,
        # The pickup's street address as DoorDash's stops card prints it under
        # the store's name, "<n> <street>, <town>[, <ST> <ZIP>]", or None — on
        # every Uber card, and on a DoorDash card whose line under the name
        # is not that shape. `pickup` stays the NAME, for showing; this is
        # what Map view searches for the pickup's pin in its place (live.html
        # mapWants), because a chain's name in the card's disc is every branch
        # and a door is one. Never a place and never the dropoff: `places`
        # and the journal are unchanged by it. See STORE_DOOR.
        'pickupLine': pickup_line,
        # ...and EVERY store's door, beside `places` and the same length, on
        # DoorDash's stops card (None where the line under a name was not a
        # door), else []. The owner, 31 Oct: "It would be great if the pins
        # for the pickup and drop off could be captured and mapped" — a
        # two-store offer has two pickups, and `pickupLine` is the first
        # one's alone. The same rule as `pickupLine` (find_stores' `doors`),
        # so `placeDoors[places.index(pickup)]` IS `pickupLine`; never a
        # dropoff, for the same reason. Map view pins each store from its own
        # door and routes through them in the card's order (live.html
        # mapWants, server.js cardOf).
        'placeDoors': list(doors) if stores else [],
        # The card's dropoff shape: how many customers it printed (1 for
        # "Customer dropoff", N for "Multiple dropoffs (N stops)", None when
        # it said neither or the count did not read), and the orders under a
        # lone customer ("Drop off 2 orders"). DoorDash's stops card only;
        # see dropoff_shape.
        'dropoffs': dropoffs,
        'dropoffOrders': dropoff_orders,
        # ...and which end the CARD said each entry of `places` was, beside it,
        # so the accumulator can ask the same question of the merged list.
        # Travels for the same reason `legDetail[].isApproach` travels: this
        # frame knows where the words sat on the screen and the merged view
        # cannot work it out afterwards, because `places` is a union across
        # frames and the text beside it is one frame's. See place_ends.
        'placeEnds': ends,
        # A full street address, which an offer card almost never shows — Uber
        # does not say where a delivery ends until it has been accepted. This is
        # here so the screen AFTER the accept can be read by the same pipeline.
        #
        # "None on every one of the 604 offer cards on file" is what this said,
        # and it was true of that corpus. Over the 900 texts on file now it is
        # FIVE, because a merchant's branch address carries the same `, ST ZIP`
        # anchor a real one does — `800 Garrest St NW, Solvane, GA 90818` off a
        # Delivery card, and two fragments. A measured claim in a comment goes
        # stale as the corpus grows, and this one was load-bearing: the
        # destination scan trusted it and had no guard of its own. It has one
        # now — see digest() in scan_pi.py, which refuses any frame carrying a
        # payout. See find_address.
        'address': find_address(text),
        # Whether this is a screen rather than an offer. See NOT_AN_OFFER.
        #
        # Reported, not acted on here: parse() says what it read and rate()
        # decides what to do about it, the same division the other doubts keep.
        'notAnOffer': bool(NOT_AN_OFFER.search(text or '')),
        # Whether this is the app's zone prompt — a bonus per order, which
        # find_pay has already refused as a payout. See PAY_IS_PER_ORDER.
        #
        # Not a doubt, and not a second refusal: the prompt has no payout left
        # once the bonus is refused, so rate() has nothing to withhold and the
        # loop writes no offer. This is only what lets the loop say WHAT the
        # payout-free frame was, so it is filed as a prompt rather than as the
        # screen that followed a card. See note_promo in journal.py.
        'promo': bool(PAY_IS_PER_ORDER.search(text or '')),
        # Whether the card REFUSED a destination, as opposed to the reader
        # simply not finding one. Uber prints "Customer dropoff" where the
        # address will be, which means the address exists and the driver has
        # not earned it yet — one tap on the phone reveals it.
        #
        # Both arrive downstream as `dropoff: None` and only this one is a
        # state anybody can act on. Said by parse() as well as by the
        # accumulator so a SINGLE frame carries it: the accumulator unions the
        # refusal across a window, which is stronger, but a reading that never
        # went through one would otherwise report a card that plainly said the
        # words as a card that said nothing.
        'endRefused': bool(DROPOFF_NOT_STATED.search(text or '')),
        # The legs behind the sum, so a caller holding readings from several
        # frames can merge the ones a single frame missed.
        # `labelled` travels with them. is_whole re-runs
        # legs_short_a_distance over this projection, and a field the rule needs
        # that does not survive the trip is a rule that quietly stops working:
        # every minutes-only leg looked unlabelled here, so a two-leg card whose
        # second distance came back as "7.3 m1" called itself whole again.
        'legDetail': [{'minutes': l['minutes'], 'miles': l['miles'],
                       'isTotal': l['isTotal'], 'labelled': l['labelled'],
                       'isApproach': l['isApproach'],
                       'lostMiles': l['lostMiles'],
                       # ...so the window can ask distance_point_lost of
                       # its merged legs too. See accumulate.py.
                       'pointLost': l['pointLost']}
                      for l in used],
        # How much of the sum above is the drive to the pickup rather than the
        # job. Null whenever the card did not split it, which is most delivery
        # cards. See to_pickup() for why it refuses rather than estimating.
        'toPickupMinutes': approach['minutes'] if approach else None,
        'toPickupMiles': approach['miles'] if approach else None,
        'items': items,
        # DoorDash's "3 stops (7.8 mi)", as printed: every store and every
        # dropoff. Shown, never priced, and not `legs` — the card times the
        # whole job in one figure, so it is one leg however many stops it has.
        'stops': stops,
        'legs': len(used),
        'milesCorrected': corrected,
        'milesUncertain': uncertain,
        # A distance is only as checkable as the time beside it. Where the card
        # states a time, check_distance has run against it — whatever the
        # distance's source, since the call moved below the lone-distance
        # branch; on a card with no minutes at all it returned the number
        # untouched, and this says whether it may still be recovered later. See
        # rate(), which is where the clock is.
        #
        # The wording used to say "on a ride card", and that was the whole
        # defect: the delivery cards this driver is mostly shown DO state a
        # time, so they were stamped checked while their distance had met no
        # check at all — and this flag gates rate()'s second attempt, so the
        # false stamp shut that door too.
        'milesChecked': minutes is not None,
        'milesHadDecimal': had_decimal,
        # Whether the card printed a distance no leg claimed, which means a leg
        # lost its minutes and took its miles with it. See
        # distance_without_a_time: this is not a number, it is the reason the
        # reading is not finished, and is_whole is where it is spent.
        #
        # Asked of THIS card's words (`mine`) against EVERY leg the frame read
        # (`found_legs`), not of the whole frame against the legs one_card
        # kept. That pairing turned the card boundary into a lost leg: once
        # a_card_above cut the upper card's `15 min (5.4 mi) total` from row
        # 908's legs, its bracket was a distance no kept leg claimed, so both
        # of the row's frames read shortATime, untimedMiles 5.4 and not whole
        # in both ports — never spoken, never settled on the panel, journalled
        # whole=0 and set aside — and no later frame could clear it, because
        # every frame shows both cards. Where the neighbour's distance was the
        # longer one the rate withheld with doubt `leg` and the panel said "a
        # leg this reading could not time — 19.4 mi of it" about a card whose
        # every leg was timed. A bracket some leg on the frame claimed is that
        # leg's distance, whichever card it belongs to; one outside this card's
        # span is the other card's business. On the week this moves `whole` on
        # rows 450 and 908 only (see the commit) and no other frame or text.
        #
        # ...and a card cut off by the bottom edge after its first leg is short
        # a timed leg too, one whose distance nobody read. See half_a_ride.
        'shortATime': (distance_without_a_time(mine, found_legs)
                       or half_a_ride(used, _where, found_legs, miles)),
        # ...and how far that leg was, which is what decides whether this is a
        # reading to hedge or one to refuse outright. See untimed_miles.
        'untimedMiles': untimed_miles(mine, found_legs),
        'complete': is_complete(pay, minutes, deadline),
        # What the card says it is. None when the card did not say — the top
        # chip may simply not have been inside the crop — which is different
        # from "not a shop order" and is kept different.
        'shop': True if SHOP_CARD.search(text) else None,
        # ...and whether it is Uber's add-on, an order to be carried WITH the
        # one in the car on the same trip, never instead of it: server.js
        # holds it beside that order at ✓ Took (placeTook). See is_addon.
        'addon': is_addon(mine, pay, _where),
        # ...and Uber's Exclusive tag, a label only. See exclusive_tag.
        'exclusive': exclusive_tag(text),
        # ...and Uber's ride product, UberX, Comfort..., a label only. See
        # ride_product.
        'product': ride_product(text, pay, _where),
        # ...and the Boost+ or Peak Pay part of the payout, a label only. See
        # boost_of.
        'boost': boost_of(mine, pay),
        'text': text,
        # ...and the same reading before normalize() flattened it.
        #
        # `text` above is what this parser works on: whitespace collapsed to
        # single spaces, so every rule can be written without caring how the
        # engine broke the lines. That flattening throws away WHICH LINE each
        # figure was on, and the card's meaning is partly in its lines: "2.4 mi
        # + 20 min" is one line and therefore one journey, while a distance and
        # a duration on separate lines are two different facts. Both of this
        # week's parser fixes were rediscovering line structure from
        # punctuation because the line structure itself had been discarded
        # before anything could look at it.
        #
        # Kept beside rather than instead: normalize() is deterministic, so the
        # flattened form can always be made again from this one, and nothing
        # downstream has to change to keep working.
        'rawText': raw_text if isinstance(raw_text, str) else str(raw_text or ''),
    }


# The defaults, and the only values these ever take if what is in config.json
# cannot be read as a number.
DEFAULT_SETTINGS = {'target': 25, 'band': 15, 'costPerMile': 0, 'pad': 0,
                    'secondsPerItem': 0}


def setting(value, fallback):
    """A number a person typed into config.json, or the default if it is not one.

    The driver is told to hand-edit this block, so `"target": "30"` with the
    quotes left on, or a value deleted to `null`, is a keystroke away — and both
    languages got it wrong in opposite directions. Python multiplied a string by
    a float and raised, inside the read guard, which reports a permanent
    misconfiguration as one bad frame and suppresses the repeat: the whole shift
    then produced one log line, no verdicts and no journal rows while the page
    kept a green dot and WAITING FOR AN OFFER. JavaScript coerced silently, and
    for a deleted target that put the accept floor at zero, which makes every
    offer an ACCEPT.

    So a number is taken from anything that reads as one — "30" is what the
    driver meant — and anything else falls back to the documented default rather
    than to a crash or to nonsense. Written the same way in both languages so
    the two cannot answer differently.
    """
    if isinstance(value, bool) or not isinstance(value, (int, float, str)):
        return fallback
    # The same guard to_number uses, for the same reason and now on the same
    # patterns. `float()` and `Number()` are each generous and generous in
    # *different* ways: Python read "1_0" as ten and refused "0x10", JavaScript
    # refused "1_0" and read "0x10" as sixteen. This block is hand-edited on the
    # driver's instruction, so a stray character is a keystroke away, and one
    # config file grading the same card against two different targets — with
    # nothing on either screen saying which — is the failure this whole function
    # already exists to prevent. Anything that is not plainly a number falls
    # back to the documented default, in both languages, identically.
    if isinstance(value, str) and not NUMERIC.match(value.strip()):
        return fallback
    try:
        n = float(value)
    except (TypeError, ValueError):
        return fallback
    if n != n or n in (float('inf'), float('-inf')):
        return fallback
    return n


# What a real offer looks like from the outside, used to catch a reading that
# cannot be true rather than a ride that is merely unusual.
#
# These come from 234 offers off a real rig. Three of them had lost a decimal
# point — $11.84 read as $1184, $12.51 as $1251 — and two more had a misread
# time that put the trip at 110 and 120 mph. All five were shown as ACCEPT, in
# green, with a spoken "accept, three thousand five hundred an hour". The
# journal flagged the first three afterwards and said nothing about the other
# two, which is the wrong end of the problem: by then the driver has already
# looked at the screen and decided.
#
# The bounds sit well clear of anything genuine in that data — the best real
# offer was $45/hr, the fastest real trip averaged 56 mph over a 115-mile
# highway run — so a card has to be misread, not just unusual, to trip them.
SANE_PAY = (1.0, 300.0)
SANE_MINUTES = (2.0, 240.0)
SANE_MPH = 75.0
# A rate no offer on these apps pays. Not a judgement about a good job — that is
# what `target` is for — but the line above which the arithmetic itself cannot
# be true, so the reading behind it is a misread rather than a windfall.
#
# Measured against the owner's own shift of 202 offers: the highest rate among
# readings whose distance was trusted was $37.29/hr. Everything above $100/hr
# that shift was a lost decimal point — $1.06 read as $106 over the same 29
# minutes and 11.8 miles, shown as ACCEPT at $219/hr; $7.06 as $158, shown at
# $351/hr; $136 over ten minutes, shown at $816/hr. This sits at five times the
# highest real one because the cost of being wrong runs both ways: a ceiling
# that clips a genuine surge hides an offer the driver should have seen.
SANE_RATE = 200.0
# ...and only once the trip is long enough for a rate to describe it.
#
# A rate ceiling on its own is wrong, because $/hr is unbounded as the duration
# shrinks: $10 for a two-minute half-mile hop is $300/hr and is an ordinary
# offer. The corpus has held that case since before this check existed, and the
# first version of this check broke it — a ceiling clipping a real offer is the
# same failure as a ceiling letting a misread through, pointed the other way.
#
# Below ten minutes a few dollars of tip dominates the rate and $/hr is a poor
# description of the card. Above it, the rate is a rate. At the boundary this
# doubts a payout over $33 for ten minutes, $100 for thirty, $200 for an hour —
# none of which these apps pay.
SANE_RATE_OVER_MINUTES = 10.0

# Every reason rate() can withhold a verdict for, in the order it asks them.
#
# SEVEN screens turn this into words — the Pi's panel and its voice, the
# driving view's label and its voice, the phone scanner, the keypad's label and
# its refusal toast — and every one of them held its own table, and every one
# was missing a different entry. The panel had no `leg`; the voice had no
# `rate`, `leg` or `screen`; the driving view had no `screen`; the phone had
# neither `leg` nor `screen`; the keypad had no `rate`. So the same card was
# named on one screen and "READ AGAIN" on the next, and the gap was widest on
# the keypad, where `rate` is the ONLY reason that catches a slipped decimal
# staying inside SANE_PAY: $11.84 typed as $118.40 — one wrong key — is
# $355/hr over twenty minutes, and the pad said "CHECK THAT AGAIN" where the
# two camera screens name the figures.
#
# The WORDS stay with each screen, because a 480x320 hat, an 800x480 panel, a
# phone, a keypad and a voice genuinely differ. What is shared is the list:
# `rpi/test_lint.py` reads it and asks every surface to cover it, and asks this
# list to be exactly what `doubt()` and `rate()` below can produce.
DOUBT_REASONS = ('pay', 'time', 'rate', 'speed', 'leg', 'screen')

# ...and the two of those a typed entry cannot reach. The keypad hands rate() a
# dict it built itself — pay, minutes, miles, no legs and no card text — so
# `leg` (most of the journey missing from a two-leg card) and `screen` (a route
# planner rather than an offer) cannot fire there. Naming them on the pad would
# be a branch no input can reach, which is this project's fourth fault class,
# so the split is written down rather than left to whoever edits next.
TYPED_DOUBT_REASONS = ('pay', 'time', 'rate', 'speed')


def doubt(pay, minutes, miles=None):
    """Why this reading cannot be true, or None if it might be.

    Only the direction that produces a wrong ACCEPT is checked. A reading that
    understates what an offer pays makes it look worse than it is, and the
    driver declines something they might have taken — a real cost, but a
    recoverable one, and the next offer is thirty seconds away. A reading that
    overstates it puts them in a car for forty minutes for six dollars.
    """
    if not isinstance(pay, (int, float)) or isinstance(pay, bool):
        return None
    if not (SANE_PAY[0] <= pay <= SANE_PAY[1]):
        return 'pay'
    if not isinstance(minutes, (int, float)) or isinstance(minutes, bool):
        return None
    if not (SANE_MINUTES[0] <= minutes <= SANE_MINUTES[1]):
        return 'time'
    # Each of the two can be sane on its own and impossible together. $136 is
    # inside SANE_PAY and ten minutes is inside SANE_MINUTES, and $816/hr is
    # neither — it is a decimal point that did not survive the read. Nothing
    # tested the pair, so five readings of one shift reached the panel as
    # ACCEPT at between $103 and $816 an hour.
    #
    # `max`, so the ceiling never loosens as the trip gets shorter. Written as
    # two branches first, and that made a STEP: below ten minutes nothing but
    # SANE_PAY's own $300 applied, so $136 over ten minutes was doubted at
    # $810/hr while the same $136 over NINE minutes was a green ACCEPT at
    # $899/hr. A guard that a shorter trip walks under is not a guard.
    #
    # Below the boundary this is a flat cap on the PAY — $33.33, the payout that
    # reaches SANE_RATE at ten minutes — because $/hr is unbounded as the
    # duration shrinks and that is the whole reason the boundary exists. It
    # refuses none of the 568 real offers on record (the largest under ten
    # minutes is $5.00) and no corpus card that is not already wrong.
    #
    # It is derived from the two constants above rather than being a third, so
    # raising SANE_RATE raises this with it. That coupling is intended: it is
    # the same ceiling.
    if pay / (max(minutes, SANE_RATE_OVER_MINUTES) / 60.0) > SANE_RATE:
        return 'rate'
    if (isinstance(miles, (int, float)) and not isinstance(miles, bool)
            and miles >= 1.0 and minutes > 0
            and miles / (minutes / 60.0) > SANE_MPH):
        return 'speed'
    return None


def rate_settings(settings=None):
    """The five settings rate() judges with, and the names of any refused.

    setting() takes anything that reads as a number, which a hand-edited
    config.json needs — but some numbers are no more a setting than "abc" is,
    and each of these four went straight into the rate in the driver's favour:
    a costPerMile of -0.30 ADDED thirty cents a mile to the pay ($16 for 30
    minutes and 12 miles: $39.20/hr, ACCEPT, against $24.80 with the cost
    charged), a negative pad or secondsPerItem shortened the trip the rate is
    divided by, and a band over 100 put the CLOSE CALL floor below zero, so
    nothing was ever a PASS. A minus sign typed by mistake turns them on.

    A refused pad, secondsPerItem or band takes its default. A refused
    costPerMile is NOT taken as 0 and left at that: the driver plainly meant to
    charge something, so the rate is reported as uncosted — a ceiling, capped
    at CLOSE CALL, exactly as when the distance cannot be read. The target is
    left alone: 0 is a deliberate "show me everything" (the corpus holds it),
    and a target below zero only goes further the same way.
    """
    s = settings or {}
    got = {k: setting(s.get(k), DEFAULT_SETTINGS[k]) for k in DEFAULT_SETTINGS}
    refused = []
    for k in ('costPerMile', 'pad', 'secondsPerItem'):
        if got[k] < 0:
            refused.append(k)
            got[k] = DEFAULT_SETTINGS[k]
    if not 0 <= got['band'] <= 100:
        refused.append('band')
        got['band'] = DEFAULT_SETTINGS['band']
    got['refused'] = refused
    return got


def rate(parsed, settings=None):
    s = settings or {}
    rs = rate_settings(s)
    target = rs['target']
    band = rs['band']
    cost_per_mile = rs['costPerMile']
    pad = rs['pad']
    seconds_per_item = rs['secondsPerItem']

    if not parsed['complete']:
        return {'ready': False, 'state': 'empty'}

    # A delivery card gives a deadline where a ride card gives a duration. The
    # subtraction happens here rather than in parse(), because it needs to know
    # the time and a parser that reads the clock cannot be held to a fixed
    # corpus. `nowMinutes` is minutes since midnight; without it a card that
    # only has a deadline stays unjudged rather than being guessed at.
    card_minutes = parsed['minutes']
    from_deadline = False
    if card_minutes is None and parsed.get('deliverBy') is not None:
        card_minutes = minutes_until(parsed['deliverBy'],
                                     setting(s.get('nowMinutes'), None))
        from_deadline = card_minutes is not None
    if card_minutes is None or card_minutes <= 0:
        return {'ready': False, 'state': 'empty'}

    # Not on a deadline card: DoorDash prints "4 items" on a restaurant
    # pickup whose time to the deadline already includes the counter wait.
    # A shop order is charged whichever way it states its time.
    shop_minutes = ((parsed['items'] or 0) * seconds_per_item / 60.0
                    if (parsed.get('shop') is True or not from_deadline) else 0.0)
    minutes = card_minutes + pad + shop_minutes
    # A trip that takes no time pays infinitely well, which is the kind of
    # arithmetic that ends in an ACCEPT on nonsense. parse() will not produce a
    # zero-minute offer, but `pad` is a number a driver edits by hand in
    # config.json and a negative one can cancel the trip out. Python raised
    # ZeroDivisionError here — killing the scan loop — while the JS returned
    # Infinity and a confident "go". Neither is a verdict.
    if minutes <= 0:
        return {'ready': False, 'state': 'empty'}
    # A distance we do not trust must not become a cost. Falling back to gross
    # overstates the rate slightly; a bad distance can understate it enormously.
    # A distance is only as checkable as the time beside it, and a delivery card
    # states none — so check_distance returned the number untouched and a lost
    # decimal went straight into the cost. "2.4 mi" read as "24 mi" is charged
    # $7.20 of mileage instead of $0.72: $18.1/hr becomes $2.5/hr, unflagged,
    # with nothing on any screen saying the distance was doubted. A ride card
    # never had this hole, because its legs carry their own minutes.
    #
    # The machinery was always there and unreachable. check_distance(25, 24.0,
    # had_decimal=False) already returns (2.4, corrected, ...) — it just needs a
    # denominator, and the denominator for a delivery card is the time left
    # until its deadline, which is worked out here because it needs the clock.
    #
    # `milesHadDecimal` is what stops the cure being worse: a card that really
    # says "10.0 mi" must not have its decimal "recovered" down to 1.0.
    miles = parsed['miles']
    miles_uncertain = parsed['milesUncertain']
    miles_corrected = parsed['milesCorrected']
    # `is False` and not a truthiness test. A caller that builds this dict by
    # hand — the keypad, a test, an older row being re-rated — has no such key,
    # and treating its absence as "not checked" let rate() recover a decimal
    # from a distance that had already been checked, or typed. A hand-entered
    # 115 miles over 63 minutes came back as 11.5. Absent means do not touch it.
    if parsed.get('milesChecked') is False and miles is not None:
        miles, recovered, doubted = check_distance(
            card_minutes, miles, bool(parsed.get('milesHadDecimal')))
        miles_corrected = miles_corrected or recovered
        miles_uncertain = miles_uncertain or doubted

    cost = 0 if miles_uncertain else (miles or 0) * cost_per_mile
    net = parsed['pay'] - cost
    # ...and whether that leaves a rate the target can be compared against.
    #
    # `target` is a NET line — the driver set it against rates with their
    # running costs already taken off. When no cost could be taken off and a
    # cost per mile is configured, `per_hour` is a gross figure, so it is an
    # UPPER BOUND on the offer rather than the offer. It may clear the target;
    # it may be nowhere near it. The rig does not know.
    #
    # Measured on the owner's own shift of 202 offers: 108 of them, 53%, were
    # rated with no running cost at all, and the overstatement on the ones that
    # did state a distance ran to a median of 30%, a p90 of 173% and a maximum
    # of 334% — where the line above this used to say "slightly". 33 of the 35
    # ACCEPTs that shift came out of that pool, and 20 of them fall below the
    # target once the distance printed on the card is charged. Against a $25
    # target the offers whose cost WAS charged had a median of $12.03/hr.
    #
    # So the verdict is capped rather than the number withheld. CLOSE CALL is
    # the honest answer to "this might clear your line and I cannot tell": the
    # driver still sees the rate, the addresses and the arithmetic, and decides.
    # What they do not get is a green light the arithmetic cannot support.
    uncosted = (cost_per_mile > 0 and cost == 0) or 'costPerMile' in rs['refused']

    per_hour = net / (minutes / 60.0)
    floor = target * (1 - band / 100.0)
    # Judged on what the card said, not on what the arithmetic made of it: `pad`
    # and the shopping allowance are the driver's own additions and a card is
    # not misread for having them applied.
    why = doubt(parsed['pay'], card_minutes, miles)
    # ...and the one kind of wrong rate that no check on the figures can reach,
    # because every figure in it is a figure the card really printed.
    #
    # A leg that lost its minutes is dropped whole, so the journey comes out
    # over the WRONG leg rather than over a damaged number: $18.40 for the five
    # minutes it takes to reach the rider, on a card whose trip leg says an
    # hour and twenty-four. $220.80/hr, green, against a true $12.40 — and
    # doubt() passes it, correctly, because $18.40 and 5 minutes are each an
    # ordinary thing for a card to say and the pair clears SANE_RATE at the
    # ten-minute floor.
    #
    # What is wrong is not a number, it is that most of the journey is not in
    # the reading at all, and the card says so in the distance it printed
    # beside the minutes that did not read. So this is asked of the shape of
    # the reading rather than of its arithmetic, and it is asked LAST: a
    # reading already doubted for its figures keeps the reason it was doubted
    # for, which is the more specific of the two.
    #
    # It withholds the verdict and keeps every figure, exactly as the other
    # doubts do. The rig goes on resampling — is_whole has been false all
    # along — and the frame that reads the leg properly clears this with it.
    if not why and most_of_the_journey_missing(parsed):
        why = 'leg'

    # ...and a screen that is not an offer at all.
    #
    # Last of the reasons, because it is the least likely and the others are
    # about figures this one has no opinion on. Withheld rather than dropped,
    # like every other doubt: if this rule ever fires on a genuine card, a
    # withheld verdict costs the driver one offer they can still see on the
    # phone, where refusing to parse would lose the row entirely and leave a
    # hole nothing could account for later. See NOT_AN_OFFER for the two real
    # screens that made it necessary — $68.18/hr in green off Uber's route
    # planner, and $376.50/hr off DoorDash saying it had no offers.
    if not why and parsed.get('notAnOffer'):
        why = 'screen'

    return {
        'ready': True,
        'minutes': minutes,
        'shopMinutes': shop_minutes,
        'net': net,
        'cost': cost,
        # Echoed back so a display can say what it deducted and why, rather
        # than showing a number nobody can reconstruct. The target and band go
        # with it because a verdict outlives the settings that produced it: a
        # stored "PASS" means nothing a month later without the line it was
        # being held to at the time.
        'costPerMile': cost_per_mile,
        'target': target,
        'band': band,
        'perHour': per_hour,
        # The same rate before running costs come off, over the same minutes.
        # A display that works this out for itself from the card's own time
        # divides by a different number as soon as `pad` or `secondsPerItem`
        # is set, and then the two rates it shows cannot be reconciled by
        # subtracting the cost it also shows.
        'grossPerHour': parsed['pay'] / (minutes / 60.0),
        'perMin': net / minutes,
        # Net, like perHour, so the two agree about what a dollar means. A
        # display showing one gross and the other net invites exactly the
        # arithmetic that does not add up.
        'perMile': (net / miles if miles and not miles_uncertain else None),
        # The distance this verdict was actually reached with, which is not
        # always the one the card appeared to state. Returned so the row that
        # gets written and the rate that gets shown cannot disagree about it —
        # a ride card's correction happens inside parse() and is already in
        # `parsed`, and a delivery card's happens here.
        'miles': miles,
        'milesUncertain': miles_uncertain,
        'milesCorrected': miles_corrected,
        # The minutes the arithmetic used from the card, and whether they were
        # a stated duration or the time left until a delivery deadline. Those
        # are different claims and a record that cannot tell them apart cannot
        # be argued with later.
        'cardMinutes': card_minutes,
        'fromDeadline': from_deadline,
        # `ready` stays true and every number is still here, because the row has
        # to reach the journal: a reading this project got wrong is the most
        # useful row in the file, and one that is quietly dropped cannot be
        # studied or counted. What is withheld is only the verdict.
        'doubt': why,
        # How much of the journey the reading could not time, when that is
        # why the verdict is being withheld. On the wire because the panel
        # says it out loud — "CHECK THE TIME" alone reads as one odd number
        # rather than as most of the trip being absent — and because a row
        # in the journal saying only 'leg' cannot be argued with later.
        'untimedMiles': parsed.get('untimedMiles') if why == 'leg' else None,
        # Whether the rate above is the offer or only a ceiling on it, so a
        # display can say which it is showing rather than leaving two different
        # kinds of number looking identical.
        'uncosted': uncosted,
        # Which settings were refused for this verdict (see rate_settings), so
        # the scanner can say so once rather than the driver wondering why a
        # cost they set never comes off.
        'refused': rs['refused'],
        'state': ('doubt' if why else
                  # An upper bound may not clear a net target. Capped, not
                  # demoted further: below the floor it is still 'no'.
                  'warn' if uncosted and per_hour >= target else
                  'go' if per_hour >= target else
                  'warn' if per_hour >= floor else 'no'),
    }
