"""Build one reading out of several frames of the same offer.

A single frame is not always a complete read. Glare across one line, a moment
of defocus, a hand passing the phone — any of these can cost a leg, and a card
listing a pickup and a trip then reports only the half that survived, which
reads as a shorter, better-paying job than it is.

The offer is on screen for tens of seconds, so there is no reason to depend on
one frame. This keeps the legs seen across a short window and sums their union.

Two things keep that safe:

  * the pay is the key. A different payout is a different offer, and the window
    resets rather than merging one card's distance into another's.
  * a leg is matched to one already seen when *either* its duration or its
    distance agrees, so re-reading the same leg does not add it twice and a
    misread field lands in the slot it belongs to, where it gets outvoted
    instead of becoming a leg of its own.
"""

import time

import offer_parser as OP

# How long readings of one offer stay mergeable. Long enough to cover the extra
# samples taken when a card appears, short enough that a card replaced by
# another with an identical payout cannot quietly inherit its legs.
WINDOW = 12.0

# ...except that it could, because 12 seconds is long enough to work through two
# cards. A fresh card is also separated from the last one by a gap: while a card
# is being worked on the loop resamples every RESAMPLE_EVERY (0.5s), so readings
# of one card arrive in a burst, and a quiet stretch means the burst ended. Two
# seconds is four times the resample cadence — long enough that it cannot fire
# inside a burst, short enough to catch the next card.
QUIET = 2.0

# Distances this close are the same leg read twice, not two legs.
SAME_LEG_MILES = 0.15

# The same ceiling the parser puts on one frame's addresses, and the parser's own
# copy of it. A window is several frames of one card, not several cards, so the
# union of what they saw should not be longer than what one of them could have
# reported.
MAX_PLACES = OP.MAX_PLACES

# How many distinct readings of one card to keep. A card is read four to eight
# times and the texts run to a few hundred characters, so this is a few kilobytes
# an offer and a megabyte or so across a shift — on a file that is already
# appended to once per reading. Bounded all the same: a card that will not settle
# is exactly the one that produces the most distinct texts, and it must not be
# the one that fills the card.
SCANS_PER_OFFER = 8

# One name that two frames put at two different ends of the job. Its own value
# rather than None, because None in `place_ends` means "no frame has said yet"
# and a later frame is allowed to fill that in — where this means "asked and
# answered twice, differently", which no further frame may overwrite. It is
# handed to the parser as None: the card contradicted itself, so the layout
# says nothing about this name and the older rules decide.
_CONTRADICTED = object()


class OfferAccumulator:
    """Merges parsed readings of one offer. Feed it every read; use what it returns."""

    def __init__(self, window=WINDOW):
        self.window = window
        # Counts the cards this accumulator has been shown, and survives reset()
        # so it never repeats. It is what lets a caller tell "the same offer,
        # read again and better" from "a different offer" without comparing
        # numbers that legitimately move as the reading improves.
        self.episode = 0
        self.reset()

    def reset(self):
        self.episode += 1
        # Whether the reset was because a *different card* is on screen, as
        # opposed to the window rolling over or a new payout arriving. Published
        # beside `episode` because the journal needs it and cannot work it out:
        # from there, two genuinely different offers paying the same to the cent
        # are indistinguishable from one card read twice, and it files them as
        # one offer with the second never written. This class is the only thing
        # in the rig that looks at the legs, which is what can tell them apart.
        self.new_card = False
        self.shop = None
        self.addon = False
        self.product = None
        self.key = None
        # Whether the payout the window is keyed on was read with its decimal
        # point (OP's `payPoint`). See point_lost.
        self.key_point = False
        self.started = 0.0
        self.last_add = 0.0
        self.legs = []          # [{'minutes': [...], 'miles': [...], 'isTotal': bool,
                                #   'labelled': bool, 'isApproach': bool,
                                #   'lostSeen': n, 'seen': n,
                                #   'noPoint': {miles}, 'pointed': {miles}}]
        # Every vote below is a TALLY, {value: frames that read it}, not a list
        # of what each frame read. A list grew by one a frame for as long as a
        # card sat there, and the slot lookups and votes walked all of it on
        # every add: 24.3 ms an add once a ride card had been read 7,200 times
        # (0.23 ms at 10), measured on this machine, on a Pi loop that adds
        # twice a read. _consensus only ever
        # asks how many frames read each value, so the tallies give it exactly
        # the same answer (rpi/test_accumulate.py, "a card read 10,000 times").
        self.items = {}
        self.stops = {}         # DoorDash's printed stop count, per frame
        # ...and its dropoff shape, per frame (OP.dropoff_shape): customers
        # printed, and the orders under a lone one. Voted as `stops` is.
        self.dropoffs = {}
        self.dropoff_orders = {}
        # Deadlines seen this window. A delivery card gives one instead of a
        # duration, so it is the denominator of the whole verdict — and it was
        # the only money-moving field taken from the last frame rather than
        # voted on. One frame reading "7:15" as "9:15" moved a 46-minute job to
        # 166 minutes, and the other way round it moves it the other way, which
        # is a PASS shown as an ACCEPT.
        self.deadlines = {}
        # Where the card said the job goes, from every frame of this window
        # rather than from the last one.
        #
        # `merged = dict(parsed)` below carries the last frame's places, and an
        # address is exactly the field a single frame loses: it sits at the edge
        # of the crop, in small type, over a map. Across one real shift the
        # journal has an address on 60 of 121 offers while individual frames of
        # the same cards had them and were overwritten. This is the same mistake
        # the comment under `merged_legs` describes, in a field nobody had
        # checked. Never voted on — an address is not arithmetic and a rate is
        # not computed from it — so what one frame saw is kept.
        self.places = []
        # How many FRAMES called each entry of that list the start, and how
        # many called it the end — kept in step with `places` by the index
        # merge_place returns, exactly as place_ends is.
        #
        # The list above is a union and cannot be voted on, for the reason
        # written there: an address is the field a single frame loses, so one
        # frame seeing it has to be enough. But WHICH END a name is was being
        # decided by the union's own order, which is the order the FRAMES
        # arrived and not the order of the journey. These two tallies are the
        # frames' own answers — each frame's find_pickup/find_dropoff run on
        # that frame's own list, where "the last place the card named" is a
        # true statement — counted rather than overwritten.
        #
        # A single frame's vote still wins when it is the only one, so nothing
        # the union was protecting is lost.
        self.pickup_votes = {}
        self.dropoff_votes = {}
        # The store's door each frame read under a pickup's name, by the same
        # index as `places` (OP's `pickupLine`). See where it is filled.
        self.pickup_lines = {}
        # ...and EVERY store's door each frame read under its name, by the
        # same index (OP's `placeDoors`, DoorDash's stops card). See where it
        # is filled.
        self.place_doors = {}
        # Which end of the job the CARD printed each of those against, beside
        # them and the same length: 0 a start, 1 an end, None the card did not
        # say. See OP.place_ends for what it is read off and the nine rows of
        # the owner's week that were labelled wrong without it.
        #
        # This list is why `places` can be a union at all. The union is
        # appended in the order the FRAMES arrived, and the two ends were being
        # taken off its ends — first entry the pickup, last entry the dropoff —
        # which is a journey order the union does not have. A frame that read
        # only the destination, arriving first, made the destination the
        # pickup.
        #
        # Voted on is the wrong shape here and a union is the wrong shape too.
        # A card states this once and states it plainly; two frames that
        # disagree about it are not two opinions to average, they are damage,
        # and the rule to_pickup already keeps for a card whose word and whose
        # layout name different legs applies unchanged: a contradiction refuses.
        # So an entry goes None the moment two frames put it at different ends,
        # and stays None for the window.
        self.place_ends = []
        # Whether any frame of this card saw the card refuse to name a
        # destination — "Customer dropoff" and no address, which is 18% of the
        # cards this rig is shown.
        #
        # A union across the window, like `places`, and for the mirror-image
        # reason. `places` keeps what ANY frame saw because a frame that missed
        # an address is not evidence there was none; this keeps what any frame
        # saw because a frame that missed the refusal is not evidence the card
        # named somewhere. Both are one-way: once seen, kept for the window.
        self.end_refused = False
        # Every distinct reading of this card, in the order they arrived.
        #
        # The merged row keeps ONE frame's text, and the whole reason this class
        # exists is that frames disagree — a leg lost to glare here, a decimal
        # dropped there, and the merge voting between them. The disagreements
        # are the record of what the OCR actually does to a real screen at
        # night, and until now every one of them was discarded the moment it was
        # outvoted. What reached the journal was the winner with no account of
        # what it beat.
        #
        # Deduplicated, because a card sitting still gives the same text several
        # times and those add nothing; capped, because this is written to an SD
        # card in a car. See SCANS_PER_OFFER.
        self.texts = []
        self.samples = 0
        # The most legs of each KIND any single frame reported.
        #
        # Two counters and not one, and the difference is a card read at six
        # times its rate. The single `max_legs` this replaces was described as
        # "no frame of a real card lists more legs than the card has, so the
        # most any single frame reported is a ceiling on the union" — and the
        # inequality in that sentence points the wrong way. Every frame seeing
        # at most N legs makes N a LOWER bound on what the card has, not an
        # upper one, so using it to trim the union throws away real legs in
        # exactly the case this class exists for: the card no single frame ever
        # read whole.
        #
        # Measured on a $16.05 two-leg ride card read three times, trip leg
        # alone then away leg twice: the window held both legs, the trim kept
        # only the away leg, and the panel drew $188.64/hr in green on a card
        # worth $32.47/hr. The frame that produced it is the one the pipeline
        # locks on, because two identical reads are what locking means.
        #
        # An approach leg and a trip leg are different kinds — the card's own
        # wording says which, see APPROACH_TAIL — so a union holding one of each
        # is not evidence of a misread. Counting them separately keeps the guard
        # the cap was written for (a misread duration inventing a leg lands in
        # the same kind as its neighbours and is outvoted there) while no longer
        # refusing a card the frames only ever saw in halves.
        #
        # THE WIDENING THE LAYOUT RULE BROUGHT, and how it is closed. This
        # paragraph first said "this week does not exercise it", which was
        # true of the week and false about the risk, and the correction is
        # left standing because the wrong version is the tempting one.
        #
        # Two caps mean the window's effective total is max_approach +
        # max_other, which can sit ABOVE the most legs any single frame read.
        # While `isApproach` came only from the word `away` — printed on 0 of
        # this driver's 1,166 cards — max_approach was always 0 and the sum was
        # one cap. offer_parser.laid_out_approach sets the same flag off the
        # card's LAYOUT, so it is 1 on the cards that state a split, and a
        # frame whose crop cut off the dropoff makes that rule refuse: that
        # frame then reports BOTH its legs as the other kind and raises the
        # other kind's ceiling for the whole window.
        #
        # Reachable with three ordinary frames, not a future hypothetical. Two
        # clean readings of a $12.45 ride card and one that lost the dropoff
        # merged to 57.0 min / 13.0 mi on a card that is 28.0 / 9.6 — $19.5/hr
        # published as $8.3/hr, `complete`, not uncertain, nothing on the glass
        # saying why.
        #
        # Closed two ways, both needed. The kinds are counted by the SLOT each
        # leg landed in rather than by the flag its frame carried, so the glare
        # frame's first leg counts as the approach the window already knows it
        # is; and the caps are RECOMPUTED over every frame instead of raised as
        # a running maximum, because a window often learns which leg is the
        # approach from its second frame and a maximum taken once keeps the
        # first frame's answer for good. Replaying all 1,166 real windows, the
        # count whose caps sum above the most legs one frame saw goes 7 -> 0.
        # rpi/test_accumulate.py checks every frame ordering, and the halves
        # case the per-kind split exists for, which is the thing to run first
        # if anyone touches this.
        self.max_approach = 0
        self.max_other = 0
        # Which slots the frames of this window put their legs in, so the two
        # caps above can be recomputed from the slot kinds as they stand NOW
        # rather than as they stood when a frame arrived. A window often learns
        # which leg is the approach from its SECOND frame, and a maximum taken
        # once, at the time, keeps the first frame's wrong answer for good.
        # Each entry is a set of distinct slot indices, because _slot_for
        # refuses a slot another leg of the same frame already took.
        #
        # A SET of those, not a list, and that is not tidiness either. A window
        # does not go stale while the card is still being read — `stale` is
        # measured from the last add, and the comment on it says so: "a card
        # stays one offer for as long as it is on screen". At RESAMPLE_EVERY
        # (0.5s) a list grows two entries a second for as long as the driver
        # looks at the card. Measured on one ordinary two-leg card: a minute on
        # screen gives 120 entries, ten minutes 1,200, an hour 7,200 — and
        # exactly ONE of them is distinct, every time, because the frames of a
        # card land in the same slots. So the list was unbounded memory and an
        # unbounded loop, run per frame on the Pi that is also relaying the
        # live picture to the panel. Deduplicating is exact: a maximum over a
        # multiset is the maximum over its set.
        self.frame_slots = set()
        self.corrected = False
        # Whether any frame's distance token printed a decimal point. ORed like
        # `hasTotal` and for the same reason: one frame reading the point is
        # enough, and losing it is what a glare frame does. Used only where the
        # merged distance came off the legs, which is also the case where
        # nothing reads it — see `merged['milesHadDecimal']`.
        self.had_decimal = False
        # A distance no leg carried, and whether the frame that read it printed
        # a decimal point: {(miles, had_decimal): frames}. Kept as pairs, not as
        # two lists, because the flag is a fact about the reading and not about
        # the card — see `merged['milesHadDecimal']` for why that distinction is
        # the whole point. Voted on like everything else that moves money: 19
        # cards on file take this path, the "Add a delivery" shape, where a plus
        # inside the bracket defeats the leg's own distance group.
        self.lone_miles = {}
        # Whether the best reading so far still has a distance it could not
        # attribute to a leg.
        #
        # "One good frame is enough, the way one frame reading the word total
        # is enough" was the rule, written as `and` across frames. The two are
        # not alike. Reading the word "total" is something a frame can only do
        # by seeing MORE of the card; not seeing an orphan bracket is something
        # a frame can do by seeing LESS. LEG_ORPHAN needs a literal "(", so one
        # character of damage is enough — `lUmin@s5 mi)` where the other seven
        # frames of that window read `(45 mi)`, which is real OCR from this
        # driver's own export.
        #
        # So the frame that read the MOST timed legs governs, and a frame that
        # did see an orphan always keeps the doubt. A worse frame can no longer
        # cancel it, and — because `and` is one-way — it could not be restored
        # afterwards by the good frames that followed. Measured on the owner's
        # own card: one character of damage turned "CHECK THE TIME" into a
        # spoken green ACCEPT at $46.87/hr on a job worth $16.14.
        #
        # Starts True so the first frame's own answer is what it becomes. See
        # OP.distance_without_a_time.
        self.short_a_time = True
        # How many timed legs the fullest frame managed, which is what "read
        # more of the card" means here. Not the leg COUNT on the merged
        # reading: that grows as slots fill across frames, and the question is
        # about one frame's own view.
        #
        # MINUS ONE, so the first frame always governs whatever it read —
        # including nothing. A DoorDash card states a deadline rather than a
        # duration and has no timed legs at all, so at zero it never cleared
        # the flag above, stayed not-whole, and every one of those cards became
        # CHECK THE TIME. Caught by the end-to-end money suite rendering real
        # card images, after the parser suites had all passed.
        self.most_timed = -1
        # ...and how far the missing leg was, for as long as it is missing. The
        # largest any frame named, because the frames disagree about what they
        # failed to read and the biggest piece is the one that decides whether
        # this reading may carry a rate at all. Meaningless once `short_a_time`
        # goes false, and cleared with it below rather than left to be read as
        # a live figure. See OP.untimed_miles.
        self.untimed_miles = None

    def _find_slot(self, leg, taken):
        """The slot this reading belongs in, or None if it belongs in no slot yet."""
        for i, slot in enumerate(self.legs):
            if i in taken:
                continue
            if leg['minutes'] in slot['minutes']:
                return i
            if leg.get('miles') is not None and any(
                    abs(m - leg['miles']) <= SAME_LEG_MILES for m in slot['miles']):
                return i
        return None

    def _match_both(self, leg, taken):
        """The open slot this reading agrees with on BOTH fields, or None.

        _find_slot answers "is there evidence this is that leg", and either
        field agreeing is evidence — the reasoning is at _slot_for and it is
        right. This answers a narrower question, asked first: is there a slot
        this leg agrees with on both, which is a stronger claim than another
        leg's agreement on one.
        """
        if leg.get('miles') is None:
            return None
        for i, slot in enumerate(self.legs):
            if i in taken:
                continue
            if leg['minutes'] in slot['minutes'] and any(
                    abs(m - leg['miles']) <= SAME_LEG_MILES for m in slot['miles']):
                return i
        return None

    def _slot_for(self, leg, taken):
        """Find the slot this reading belongs in, or open a new one.

        A leg matches on *either* field agreeing, not on one chosen field. That
        matters because each field fails differently and neither is reliable
        alone:

          * keying on distance alone files a misread distance as a brand new
            leg. One frame reading "23 min (8.4 mi)" as "(3.4 mi)" turned a
            28-minute offer into a 51-minute one and it stayed that way for the
            rest of the window — 3.4 miles in 23 minutes is a perfectly
            believable 9 mph, so no plausibility check can catch it.
          * keying on duration alone loses the case where the duration is what
            was misread and the distance proves the legs are the same.

        Either field agreeing is evidence; both disagreeing is a different leg.

        `taken` holds the slots this frame has already used, so a card genuinely
        listing two legs of equal duration keeps both — within a single frame
        they are certainly distinct, however alike they read.
        """
        found = self._find_slot(leg, taken)
        if found is not None:
            return found
        self.legs.append({'minutes': {}, 'miles': {}, 'isTotal': False,
                          'labelled': False, 'isApproach': False,
                          'lostSeen': 0, 'seen': 0,
                          'noPoint': set(), 'pointed': set()})
        return len(self.legs) - 1

    def _is_a_different_card(self, parsed, detail, now):
        """Is this reading a new offer that happens to pay the same to the cent?

        The payout alone cannot tell them apart, and getting it wrong is not a
        near miss: a replacement card whose legs match none of the stored slots
        opens new slots, the trim at `_merged` keeps the best-supported ones —
        always the previous card's, which have been seen more often — and the
        new offer is reported *entirely* with the old one's time and distance.
        A 11-minute $63/hr job was shown as a 28-minute $20/hr one, and because
        the contaminated merge reproduces the old card's signature exactly the
        loop stops resampling and never looks again.

        Nothing is a new card while it still lines up with the one on record.
        That test comes first and outranks everything below it: a reading that
        matches a stored leg *is* that card, however long it took to arrive.

        Only once nothing lines up do two further signals get a say, and between
        them they separate a new card from a new *leg* of the card already being
        read, which is the case the merging exists for and must survive:

          * a quiet stretch. Readings of one card arrive in a burst; a gap means
            the burst ended.
          * whether the frame is looking at a whole journey. A frame that
            finally catches a leg glare had been hiding shows a *fragment* — one
            plain leg — and matches nothing only because that leg is new to us.
            A replacement card shows the whole thing: both legs, or a line
            tagged as the total. So a fragment is never allowed to be a new
            card, however little of it lines up.

        Counting legs against the card on record is not enough for that second
        test. Two frames that each catch a different single leg of the same
        two-leg card leave the record believing the card has one leg, so the
        second frame clears any count-based bar and resets away the first —
        losing exactly the merge this class exists to perform.
        """
        # A card with no legs at all - the delivery card that states a
        # deadline instead of a duration - used to stop here and be declared
        # the same card forever. Nothing about it could ever line up or fail to
        # line up, because there was nothing to line up WITH, so the only
        # remaining guard was the stale window: a genuinely different offer
        # paying the same to the cent inside twelve seconds merged into the old
        # episode and was published with the old card's distance and the old
        # card's deadline. Measured: a $21.53/hr offer shown as a $53.49/hr
        # ACCEPT, filed as no journal row at all because `episode` never moved.
        #
        # Such a card states two things this class can compare instead: where it
        # goes, and when it is due. ONE of them differing is OCR - the deadline
        # is voted on for precisely that reason, and the distance is too. BOTH
        # differing is a different card, and requiring both is what keeps a
        # misread frame from throwing away a good window.
        if not self.legs and not detail:
            return self._legless_replacement(parsed, now)
        if not self.legs:
            return False
        if not detail:
            return False
        for leg in detail:
            if self._find_slot(leg, set()) is not None:
                return False        # something lines up: the same card.

        # Only now does the gap get a say. It used to be tested first and on its
        # own, which threw the card away whenever a re-read arrived late — and
        # the motion gate fires once per card, so a second look is *often* late.
        # A frame that had lost the pickup leg to glare then became the whole
        # answer: 28 minutes and 9.6 miles collapsed to 23 and 8.4, a $20.51/hr
        # PASS was published as $25.90/hr ACCEPT, and the journal filed it as a
        # second offer. A reading that lines up with the card on record is that
        # card, however long it took to arrive.
        quiet = bool(self.last_add) and (now - self.last_add) > QUIET
        # `len(detail) >= 2` is deliberately NOT enough on its own any more.
        #
        # A card that prints its legs AND a total line parses to the total
        # alone, so the window's record is one total leg. A later frame that
        # loses the total line reports the two ordinary legs, they line up with
        # nothing, and two legs used to mean "replacement card" - resetting the
        # window inside the burst, with no quiet gap, on a frame that is the
        # SAME card read slightly worse. Measured on the corpus's own card:
        # 22 min and 6.0 mi became 22 min and 2.0 mi, whole and unflagged, and
        # the journal filed it a second time.
        #
        # The whole-journey signal is still worth having - a fragment must never
        # be allowed to replace a card - but it has to be a signal about the
        # NEW frame being complete, not merely plural. A frame carrying a total
        # is a whole journey; a frame carrying two legs is a whole journey only
        # when the card on record is not itself a total.
        held_total = any(slot['isTotal'] for slot in self.legs)
        whole_frame = (any(l.get('isTotal') for l in detail)
                       or (len(detail) >= 2 and not held_total))
        return quiet or whole_frame

    def _legless_replacement(self, parsed, now):
        """Is this a different card, on a shape that states no legs at all?

        Only the deadline delivery card reaches here. It gives a payout, a
        distance and a time it is due, and the payout is already the key - so
        the two fields left to compare are the distance and the deadline.

        Both must disagree. A single field differing is what OCR does all day,
        and it is exactly why the deadline and the lone distance are voted on
        rather than taken from one frame; treating one disagreement as a new
        card would throw away a good window every time a frame misread a digit.
        Two independent fields disagreeing at once is not a misreading.
        """
        deadline = parsed.get('deliverBy')
        miles = parsed.get('miles')
        seen_by = _consensus(self.deadlines) if self.deadlines else None
        seen_miles = (_consensus(_values(self.lone_miles))
                      if self.lone_miles else None)
        moved_by = (deadline is not None and seen_by is not None
                    and deadline != seen_by)
        moved_miles = (miles is not None and seen_miles is not None
                       and abs(miles - seen_miles) > SAME_LEG_MILES)
        return moved_by and moved_miles

    def add(self, parsed, now=None):
        """Merge one reading in, and return the combined view of the offer.

        Returns a dict shaped like a parse result, so callers can hand it
        straight to rate() without caring how many frames it came from.
        """
        # The monotonic clock: `now` only ever measures the gap since the last
        # reading (QUIET, the stale window), never a moment anything is stamped
        # with. On the wall clock an NTP step forward between two reads of one
        # card made the gap an hour and closed the window on it, a new episode
        # for the same card; a step back made every gap negative, so neither
        # QUIET nor the window could close it again until the clock caught up
        # (rpi/test_accumulate.py, "the wall clock stepping").
        now = time.monotonic() if now is None else now
        pay = parsed.get('pay')

        # Nothing to key on, or nothing to add: pass it through untouched.
        if pay is None or pay <= 0:
            return dict(parsed, mergedFrom=0)

        detail = [l for l in (parsed.get('legDetail') or []) if l.get('minutes') is not None]

        key = round(pay, 2)
        point = bool(parsed.get('payPoint'))
        # The same card read with its payout's point and without it: one
        # payout, the one the point was read in. See point_lost. Asked before
        # the window can close on the difference, and only of a window still
        # open (`stale` below is the same test).
        if (self.key is not None and key != self.key and self.last_add
                and now - self.last_add <= self.window):
            if point and not self.key_point and point_lost(self.key, key, parsed):
                # The window was keyed on the lost-point figure: it keeps every
                # frame it holds, under the figure read with its point.
                self.key = key
                self.key_point = True
            elif not point and self.key_point and point_lost(key, self.key, parsed):
                # This frame lost the point the window already read.
                key = self.key
                parsed = dict(parsed, pay=key, payPoint=True)
                point = True
        # Asked before the `or` can short-circuit it, and before reset() throws
        # away the leg slots it reads. The answer has to survive the reset, so
        # it is stored after: this is the one signal that separates a
        # replacement card from a re-read, and the journal has no other.
        different = self._is_a_different_card(parsed, detail, now)
        # Stale is measured from the LAST reading, not the first.
        #
        # It used to be `now - self.started`: a stopwatch begun when the card was
        # first seen, which expired while the driver was still looking at the
        # card and filed the same offer again. One real card read sixteen times
        # over 45 seconds became FIVE offers. Across this driver's journal, 90
        # cards were filed more than once — 104 surplus rows, 7.6% of it, each
        # one counted again in every median on the offers page, and eleven of
        # them disagreeing with themselves about the distance.
        #
        # A burst is bounded by silence, which is what QUIET a few lines up
        # already says: "readings of one card arrive in a burst; a gap means the
        # burst ended". So the window now closes after `window` seconds of
        # nothing, and a card stays one offer for as long as it is on screen.
        # What separates two offers is unchanged and does not rely on this: a
        # different payout keys differently, and a replacement paying the same
        # to the cent is caught by _is_a_different_card, which outranks the
        # clock and was written for exactly that case.
        stale = bool(self.last_add) and (now - self.last_add) > self.window
        if key != self.key or stale or different:
            self.reset()
            self.new_card = different
            self.key = key
            self.key_point = point
            self.started = now

        self.samples += 1
        self.last_add = now

        # The per-kind caps are taken AFTER the slot loop below, not here. See
        # the note beside `self.max_approach`: counting a frame's own flags
        # lets one frame that failed to recognise the approach inflate the
        # other kind's cap, and a glare frame is exactly such a frame.
        self.corrected = self.corrected or bool(parsed.get('milesCorrected'))
        self.had_decimal = self.had_decimal or bool(parsed.get('milesHadDecimal'))
        if parsed.get('miles') is not None and not any(
                l.get('miles') is not None for l in detail):
            _tally(self.lone_miles, (parsed['miles'],
                                     bool(parsed.get('milesHadDecimal'))))
        _timed_here = len(detail)
        if _timed_here > self.most_timed:
            # A fuller reading than anything before it, so its answer governs
            # in both directions. This is the only thing that may CLEAR the
            # doubt: a frame with no more timed legs than its predecessors has
            # not shown the card is whole, it has only failed to notice what
            # they saw.
            self.most_timed = _timed_here
            self.short_a_time = bool(parsed.get('shortATime'))
            if not self.short_a_time:
                self.untimed_miles = None
        elif parsed.get('shortATime') and _timed_here >= self.most_timed:
            # As full as the best so far, and it can see a gap the best one
            # missed. Evidence of a gap wins a tie, the way every other one-way
            # signal here is unioned — isTotal, labelled, isApproach,
            # end_refused, shop — because losing a signal is what a glare frame
            # does. A frame that read LESS says nothing and is ignored, which is
            # what keeps a card already read whole from flickering back.
            self.short_a_time = True
        lost = parsed.get('untimedMiles')
        if isinstance(lost, (int, float)) and not isinstance(lost, bool):
            if self.untimed_miles is None or lost > self.untimed_miles:
                self.untimed_miles = lost

        # What this frame read, kept beside what the others did. Raw where the
        # reader gave it raw: the line breaks are the part a later question is
        # most likely to need, and normalize() can always flatten it again.
        seen = parsed.get('rawText') or parsed.get('text') or ''
        if seen and seen not in self.texts and len(self.texts) < SCANS_PER_OFFER:
            self.texts.append(seen)

        # The order the legs claim their slots in, which was the card's print
        # order and should not be. A leg agreeing with a slot on ONE field is
        # evidence; a leg agreeing on BOTH has a better claim on it, and
        # printing order was deciding between them.
        #
        # Row 298 of the owner's week is the shape. Frame 0 read the card as a
        # single leg, 5 min (1.4 mi), so the window opened one slot holding
        # both numbers. Frames 1 and 2 read two legs — 5 min with no distance,
        # then 5 min (1.4 mi). The distance-less leg came first, matched that
        # slot on minutes alone, and took it; the leg that agreed on both was
        # pushed into a slot of its own. So the one distance that had been read
        # was counted in BOTH slots and 1.4 miles became 2.8.
        #
        # Note what the fault is NOT. A merged slot carrying a distance while
        # also flagged `lostMiles` is ordinary and right — it means some frames
        # read this leg's distance and some missed it, which is the whole
        # reason the window exists, and three rows of the owner's week are that
        # shape (307, 853, 951) and are correct. Row 298 is the different
        # thing: the 1.4 miles in that slot were never read as THAT leg's
        # distance by any frame. They are frame 0's reading of the other leg,
        # filed under the wrong slot.
        #
        # The damage is not the label. legs_short_a_distance looks for a leg
        # with no miles, found none, so `milesUncertain` went False and
        # is_whole True: a card whose first leg's distance was never read was
        # published as settled, 10 min over 2.8 mi at $18.96/hr, state `no`,
        # and the loop stopped resampling it. What every frame actually read is
        # 10 minutes and 1.4 miles with one distance missing — which rate()
        # reports as a ceiling, $24.00/hr with `uncosted`, state `warn`.
        #
        # Two passes rather than a sort: `taken` moves as slots are claimed, so
        # a key computed up front would be stale by the time it was used.
        _both = []
        _rest = []
        _claimed = set()
        for _k, _leg in enumerate(detail):
            _i = self._match_both(_leg, _claimed)
            if _i is None:
                _rest.append(_k)
            else:
                _both.append(_k)
                _claimed.add(_i)
        taken = set()
        for leg in (detail[_k] for _k in _both + _rest):
            index = self._slot_for(leg, taken)
            taken.add(index)
            slot = self.legs[index]
            slot['seen'] += 1
            _tally(slot['minutes'], leg['minutes'])
            if leg.get('miles') is not None:
                _tally(slot['miles'], leg['miles'])
                # Which distances some frame read with no point at 10 mi or
                # more (OP's pointLost), and which some frame read otherwise.
                # Asked of the winning distance below: suspect until a frame
                # of the card reads that figure with its point.
                (slot['noPoint'] if leg.get('pointLost')
                 else slot['pointed']).add(leg['miles'])
            # One frame calling it a total is enough; the word is rarely
            # hallucinated and missing it is the common failure.
            slot['isTotal'] = slot['isTotal'] or bool(leg.get('isTotal'))
            # Whether the card ever labelled this leg part of the journey.
            # OR across frames, like isTotal: one frame reading the word is
            # enough, and losing it is what a glare frame does. is_whole
            # re-runs the short-a-distance rule over the merged legs, so a
            # label that does not survive the merge is a rule that stops
            # working on exactly the readings the merge exists for.
            slot['labelled'] = slot['labelled'] or bool(leg.get('labelled'))
            # ...and which leg is the drive to the pickup, ORed for the same
            # reason. A frame that loses the word "away" to glare must not turn
            # a card whose split was already read back into one that never
            # stated it — the journal would then record the approach as
            # unknown on a card that said it plainly.
            slot['isApproach'] = slot['isApproach'] or bool(leg.get('isApproach'))
            # ...and the other way a leg says it travels: a bracket printed
            # where its distance should be. COUNTED, not ORed, and the
            # difference is a card this rig really reads.
            #
            # ORing it looked safe on the grounds that a slot which later gains
            # a distance is part of the journey anyway. The slot it lands on
            # falsely is the one that never gains one: a pickup-wait line. On
            # "Avg. wait time at pickup: 1 min 18 mins (2.6 mi) Wedgemarsh Rd",
            # a single frame truncated at the crop edge loses the "18 mins" and
            # the wait line's tail then BEGINS with the bracket that belongs to
            # the leg after it. One such frame anywhere in the window stamped
            # the wait line for good: the merge still recovered the card exactly,
            # 31 minutes and 7.0 miles, and came back permanently uncertain and
            # never whole - so rate() dropped the mileage, $13.45/hr was
            # published as $17.52/hr, and the card was never spoken.
            #
            # A majority is what the rest of this class does with a field that
            # frames disagree about, and it is right here for the same reason:
            # this is one frame's claim about damage, not a fact about the card.
            slot['lostSeen'] += 1 if leg.get('lostMiles') else 0

        # Now the per-kind caps, counted by the SLOT each leg landed in rather
        # than by the flag the frame itself carried.
        #
        # This is not tidying. Counting the frame's own flags means a frame
        # that did not recognise the approach reports every one of its legs as
        # the other kind, and `max_other` is a maximum, so that one frame
        # raises the other kind's ceiling for the whole window. A glare frame
        # is precisely such a frame: laid_out_approach refuses a card whose
        # dropoff was cut off, so its first leg comes back unflagged even
        # though the window already knows what that leg is.
        #
        # Measured on three ordinary frames — two clean readings of a $12.45
        # ride card and one that lost the dropoff — the window went to caps
        # (1, 2), kept three slots, and merged to 57.0 min / 13.0 mi on a card
        # that is 28.0 / 9.6. $19.5/hr published as $8.3/hr, complete and not
        # uncertain, with nothing on the glass saying why. Counted by slot the
        # same three frames give (1, 1): the glare frame's first leg lands in
        # the slot already marked the approach, its 29-minute leg is outvoted
        # 2 to 1, and the card reads 28.0 / 9.6.
        #
        # The halves case the per-kind split was written for still works, and
        # that is the thing to check before touching this: one frame reading
        # only the approach and another reading only the trip give (1, 0) then
        # (1, 1), so both survive.
        # Recomputed over EVERY frame, not raised by this one. A maximum that
        # only ever grows keeps the answer a frame gave before the window knew
        # what it was looking at: the first frame of a two-leg card often does
        # not fire the layout rule, reports (0, 2), and that 2 is the other
        # kind's ceiling for the rest of the window even after the second frame
        # settles it. Four of the owner's 1,166 windows sat in exactly that
        # state. Bounded by the number of DISTINCT slot combinations the
        # frames produced, which is one on an ordinary card, so this is a
        # handful of comparisons however long the card sits on screen.
        self.frame_slots.add(frozenset(taken))
        self.max_approach = 0
        self.max_other = 0
        for _touched in self.frame_slots:
            _here = sum(1 for i in _touched if self.legs[i].get('isApproach'))
            self.max_approach = max(self.max_approach, _here)
            self.max_other = max(self.max_other, len(_touched) - _here)

        if parsed.get('items') is not None:
            _tally(self.items, parsed['items'])
        if parsed.get('stops') is not None:
            _tally(self.stops, parsed['stops'])
        if parsed.get('dropoffs') is not None:
            _tally(self.dropoffs, parsed['dropoffs'])
        if parsed.get('dropoffOrders') is not None:
            _tally(self.dropoff_orders, parsed['dropoffOrders'])
        if parsed.get('deliverBy') is not None:
            _tally(self.deadlines, parsed['deliverBy'])
        # Capped where the parser caps its own list, so a window of frames that
        # each read the map slightly differently cannot grow one.
        # The parser's own rule, on this frame's own text, before the union
        # below throws the connection between the two away. Asked here because
        # this is the only place both halves exist at once: `self.places` is a
        # union across frames and `text` is one frame's, so by the time _merged
        # runs there is no text that can be said to belong to the list.
        if OP.DROPOFF_NOT_STATED.search(parsed.get('text') or ''):
            self.end_refused = True
        _ends = parsed.get('placeEnds') or []
        for _i, place in enumerate(parsed.get('places') or []):
            if len(self.places) >= MAX_PLACES:
                break
            # Not an exact match: two frames one comma apart give "Vosk Pkwy
            # NW, Ivyhame" and "Vosk Pkwy NW Ivyhame", and a union on exact
            # strings keeps both — which the offers page renders, arrow and
            # all, as a two-stop route that never happened. See OP.same_place.
            at = OP.merge_place(self.places, place)
            # ...and the store's door this frame read under that name (OP's
            # `pickupLine`, DoorDash's stops card), kept by the same index:
            # the line sits under the name at the card's edge and is the
            # field a frame loses, so one frame seeing it is enough, as with
            # `places`. The fuller of two readings stands — "…, 90660 GA"
            # over the same line with the edge's "30." — longest, an earlier
            # one on a tie. Asked of THIS frame's pickup only, so a door is
            # never kept against a name the frame did not call the start.
            # ...and every store's door the same way (OP's `placeDoors`),
            # beside its own name: the owner's 31 Oct two-store card has a
            # pickup at each. Only off a frame whose `placeDoors` IS beside
            # its `places` (the same length: a stops card), fuller reading
            # standing, as the pickup's.
            _doors = parsed.get('placeDoors') or []
            if len(_doors) == len(parsed.get('places') or []) and _i < len(_doors):
                _door = _doors[_i]
                if _door and len(_door) > len(self.place_doors.get(at) or ''):
                    self.place_doors[at] = _door
            _line = parsed.get('pickupLine')
            if _line and place == parsed.get('pickup') and (
                    len(_line) > len(self.pickup_lines.get(at) or '')):
                self.pickup_lines[at] = _line
            # This frame's own verdict on which end this name is, counted by
            # the same index. `place` and parsed['pickup'] are both strings out
            # of THIS frame's own list, so comparing them is exact — the fuzzy
            # part of the join has already happened, above, and told us where
            # the two readings met.
            #
            # ONLY FROM A FRAME THAT SAW BOTH ENDS, and this clause is the
            # whole correctness of the vote. A frame that read one name calls
            # it the pickup because it is the only place it has — that is
            # find_pickup's positional default, not a reading, and counting it
            # as evidence let the default outvote the frames that actually
            # distinguished the two ends.
            #
            # Measured on the owner's week without it: 5 rows published the
            # SAME place as both ends, which find_dropoff forbids outright —
            # "where a job starts is not where it ends, whatever else is true",
            # the rule it calls the commonest wrong answer the parser ever
            # gave. Row 397 came out `Hidemoor Ct` → `Hidemoor Ct` where one
            # frame had plainly read `Dairy Queen Grill & Chill (…)` → `Hidemoor
            # Ct`, and row 480 came out REVERSED, the street as the pickup and
            # the deli as the destination. 0 of 1,166 rows did either before
            # this vote existed.
            #
            # It also subsumes the row-18 case the card_spoke clause was
            # written for: seven frames reading only the trip leg now say
            # nothing at all rather than saying it seven times.
            if not (parsed.get('pickup') and parsed.get('dropoff')):
                pass
            elif place == parsed.get('pickup'):
                self.pickup_votes[at] = self.pickup_votes.get(at, 0) + 1
            elif place == parsed.get('dropoff'):
                self.dropoff_votes[at] = self.dropoff_votes.get(at, 0) + 1
            # Kept in step with the list above by the index that merge told us
            # it used, rather than by matching the strings a second time. The
            # two readings this window is joining are by definition the ones
            # that do not match on sight.
            while len(self.place_ends) <= at:
                self.place_ends.append(None)
            said = _ends[_i] if _i < len(_ends) else None
            if said is None:
                continue
            was = self.place_ends[at]
            if was is None:
                self.place_ends[at] = said
            elif was != said:
                # Two frames, two different ends, one name. See the comment on
                # self.place_ends: that is damage, not a vote. Refuse for the
                # window, and the older rules below decide this card.
                self.place_ends[at] = _CONTRADICTED

        return self._merged(parsed)

    def _within_caps(self, slots):
        """Drop slots beyond what any one frame saw OF THAT KIND.

        More slots of a kind than any frame ever reported of that kind means at
        least one is a misread, so the best-supported survive — the ones most
        frames agreed on. Counting kinds separately is what stops a card whose
        approach and trip legs were never seen in the same frame from losing
        one of them; see `self.max_approach`.

        Order is preserved. The legs are the journey in the order the card
        printed it, and `to_pickup` reads the first one.
        """
        keep = []
        for approach, cap in ((True, self.max_approach), (False, self.max_other)):
            group = [l for l in slots if bool(l.get('isApproach')) is approach]
            # A cap of zero for a group that has members cannot happen — a slot
            # is only ever of a kind because some frame reported that kind — so
            # there is no arithmetic here that can empty a group it should not.
            if cap and len(group) > cap:
                group = sorted(group, key=lambda l: -l['seen'])[:cap]
            keep.extend(id(l) for l in group)
        return [l for l in slots if id(l) in keep]

    def _merged(self, parsed):
        legs = list(self.legs)
        totals = [l for l in legs if l['isTotal']]
        used = totals or legs
        used = self._within_caps(used)

        minutes = None
        miles = None
        for slot in used:
            minutes = (minutes or 0) + _consensus(slot['minutes'])
            if slot['miles']:
                miles = (miles or 0) + _consensus(slot['miles'])
        # The legs behind the sum, rebuilt from the window rather than inherited
        # from whichever frame happened to be last.
        #
        # `dict(parsed)` below carries the last frame's own legDetail, and this
        # file already knows what that costs — the comment under `milesUncertain`
        # is about exactly the same mistake with a different field. It did not
        # matter while nothing read legDetail off a merged reading; it matters
        # now that is_whole does. Measured: a window that had already recovered
        # the trip distance from a good frame, correct at 8.4 miles and not
        # uncertain, went back to `whole: False` the moment one later frame lost
        # it again — so a card the rig had read correctly stopped being spoken,
        # kept being resampled, and was written to the journal as a fragment,
        # which keeps it out of every median on the offers page.
        merged_legs = [{'minutes': _consensus(slot['minutes']),
                        'miles': _consensus(slot['miles']) if slot['miles'] else None,
                        'isTotal': slot['isTotal'],
                        'labelled': slot['labelled'],
                        'isApproach': slot['isApproach'],
                        # A strict majority of the frames that saw this slot.
                        # See where lostSeen is counted.
                        'lostMiles': slot['lostSeen'] * 2 > slot['seen'],
                        # The winning distance read only without its point.
                        # See where noPoint is gathered.
                        'pointLost': bool(slot['miles']) and (
                            _consensus(slot['miles']) in slot['noPoint']
                            and _consensus(slot['miles']) not in slot['pointed'])}
                       for slot in used]

        # One definition of the rule, in the parser, asked about the merge's own
        # legs. A second copy here would be a second thing to get wrong, and the
        # first version of it already was: it exempted the case where no leg had
        # a distance at all, which is the worse one. It is asked further down,
        # once the merged distance exists — the single-leg clause turns on what
        # the reading ended up with, not on what the legs alone carried.

        merged = dict(parsed)
        merged['minutes'] = minutes if minutes else parsed.get('minutes')
        # Rounded, because this is where the sum is actually made on the rig and
        # binary floating point does not agree that 3.5 + 6.1 is 9.6. Twenty of
        # one shift's 234 offers reached the journal as 9.600000000000001 or
        # 17.299999999999997, and from there the CSV export and everything
        # reading it. A card gives one decimal place; so does a sum of them.
        # A distance no leg claimed is voted on like everything that moves
        # money. It used to be whichever frame arrived last: a card reading
        # "2.4 mi" as "24 mi" in one frame out of five published the misread one
        # in every arrival order that put it at the end, and there is no leg
        # duration beside it for check_distance to catch it with.
        had_decimal = self.had_decimal
        lone_uncertain = False
        if miles is None and self.lone_miles:
            miles = _consensus(_values(self.lone_miles))
            # ...and the decimal point travels WITH the winning reading, rather
            # than being ORed across the window like the flags above it. The
            # difference is the whole case this flag exists for. "2.4 mi" read
            # as "24 mi" by three frames of four is published as 24 miles, and
            # the one frame that saw the point would — under an OR — be enough
            # to tell rate() the card printed one, which is exactly what forbids
            # recovering the 24 back to 2.4. The flag would then block the fix
            # for the misreading that its own evidence proves.
            #
            # Asked of the winning value's own frames it is right either way: if
            # 24 won and none of those frames saw a point, recovery is allowed
            # and lands on 2.4; if the card really says "24.0" and one frame
            # dropped the point, the frames that read 24 still carry it and
            # recovery stays forbidden.
            had_decimal = any(d for v, d in self.lone_miles if v == miles)
            # ...and then judged against the merged minutes, by the same rule
            # that judges a single frame's distance.
            #
            # Two frames of ONE token can arrive here as two different numbers:
            # the frame that also caught the duration has had its decimal point
            # put back by the parser, and the frame that lost both reports the
            # raw ten-times-larger reading. A tie breaks towards the larger
            # value - the cautious choice for two genuinely different readings,
            # and exactly the wrong one here - so the corrupt reading won and
            # `milesChecked` then locked it in, because the minutes came from
            # the good frame's leg and rate() therefore never re-checked it.
            # Measured: 24 miles published on a 2.4 mile job, $25.29/hr where
            # the good frame alone rates $43.80/hr.
            #
            # Folding a ten-times reading back before the vote was the obvious
            # fix and it is wrong in the other direction: a card that really
            # says 24 miles, misread once as "2.4", would fold to 2.4 and
            # publish a green ACCEPT on a job with ten times the driving. So the
            # question is not "do these look like one token" but "is this
            # distance possible in this time", which is check_distance's whole
            # job and is already tuned for it. It is asked here with the winning
            # reading's OWN decimal flag, exactly as parse() asks it of one
            # frame, so one frame and eight agree about the same card.
            miles, lone_fixed, lone_doubt = OP.check_distance(
                minutes, miles, had_decimal)
            self.corrected = self.corrected or lone_fixed
            lone_uncertain = lone_doubt
        merged['miles'] = (OP.round2(miles) if miles is not None
                           else parsed.get('miles'))

        # The sum is a different distance from any frame's, so it needs judging
        # on its own. `dict(parsed)` carried the *last frame's* verdict on its
        # own distance, and the merge then replaced the distance that verdict
        # was about. One frame losing the leading digit of "23 min" reads 8.4
        # miles in 8 minutes, flags the distance unreadable and is correctly
        # outvoted on the numbers — but the flag it raised stayed on the merged
        # 9.6 miles over 28 minutes, a perfectly ordinary 21 mph. rate() reads
        # that flag to decide whether to charge mileage at all, so the cost
        # silently vanished and a $20.51/hr PASS was shown as a $26.68/hr
        # ACCEPT, with "distance unreadable" printed next to a distance that
        # was never in doubt.
        #
        # Recovery is not re-attempted here, only doubt: the legs were already
        # offered a decimal point individually in parse(), and dividing a *sum*
        # by ten is not a correction any single misread can justify.
        _, _, uncertain = OP.check_distance(merged['minutes'], merged['miles'],
                                            had_decimal=True)
        short_a_leg = OP.legs_short_a_distance(merged_legs, merged['miles'])
        # ...and a distance read with its point lost under the speed line,
        # which parse() flags per frame and this projection would otherwise
        # drop: three frames of `50 min (45 mi) total` merged to a trusted 45
        # miles, PASS, where every one of them alone was CLOSE CALL.
        point_lost = OP.distance_point_lost(merged_legs)
        merged['milesUncertain'] = (uncertain or short_a_leg or lone_uncertain
                                    or point_lost)
        # Correcting is only ever advisory — it colours a note, it does not move
        # money — so it is remembered across the window rather than taken from
        # whichever frame happened to be last. If any frame needed a decimal put
        # back, the distance is worth a glance.
        merged['milesCorrected'] = self.corrected
        # Both of these used to come from `dict(parsed)`, which is the frame
        # that happened to arrive last. Together they decide whether rate() may
        # divide the merged distance by ten — so on a card with no stated
        # duration the journal stored 24 miles or 2.4 depending on nothing but
        # frame order, and neither is a fact about a frame.
        #
        # `milesChecked` is a fact about the merged MINUTES: it says a duration
        # stood beside the distance when check_distance ran, and the duration
        # that matters is the merged one, not the one the last frame happened to
        # read. It is also the gate on rate()'s second attempt, so a frame
        # arriving with a stray `True` shuts a door the merge had open.
        #
        # `milesHadDecimal` is a fact about the merged DISTANCE, and follows it:
        # from the winning lone reading when the distance came from there, and
        # otherwise from the whole window, where it decides nothing — a distance
        # off the legs always has minutes beside it, so `milesChecked` is True
        # and rate() never asks.
        merged['milesHadDecimal'] = had_decimal
        merged['milesChecked'] = merged['minutes'] is not None
        # ANDed rather than ORed, unlike everything above it. The others ask
        # "did any frame see this?"; this one asks "has any frame managed to
        # read the whole journey yet?", and a single frame that did is the
        # answer. Without it, `dict(parsed)` hands the merge whichever frame
        # happened to arrive last, so a card the rig had already read properly
        # goes back to unfinished the moment one glare frame loses a leg.
        merged['shortATime'] = self.short_a_time
        # Tied to the flag above rather than carried on its own. A frame that
        # read the leg properly answers the question these two exist to ask, so
        # the distance the earlier frames could not time is no longer a fact
        # about this reading — and left standing it would go on withholding the
        # verdict from a card the rig has since read whole.
        merged['untimedMiles'] = self.untimed_miles if self.short_a_time else None
        # Every distinct frame's reading, so a question about the OCR can be
        # asked of what it really produced rather than of the one frame that
        # happened to win. See `self.texts`.
        merged['scans'] = list(self.texts)
        # Voted on, like the minutes and the distance. This took whichever
        # frame happened to be last, so a single misread outvoted every good
        # reading before it purely by arriving after them — and the item count
        # is not decoration, it buys shopping time. At 90s an item, "12 items"
        # misread as "2" on the last frame of a $18.40 shop order took a
        # 56-minute job to 41 minutes and $17.75/hr PASS to $24.25/hr, on two
        # frames out of three that said 12.
        merged['items'] = _consensus(self.items) if self.items else parsed.get('items')
        # ...and the stop count the same way, for the same reason: the last
        # frame alone would let one misread ("1 stops" for 4) stand.
        merged['stops'] = _consensus(self.stops) if self.stops else parsed.get('stops')
        merged['dropoffs'] = (_consensus(self.dropoffs) if self.dropoffs
                              else parsed.get('dropoffs'))
        merged['dropoffOrders'] = (_consensus(self.dropoff_orders) if self.dropoff_orders
                                   else parsed.get('dropoffOrders'))
        # Kept rather than voted on — see `self.places`. Everything above this
        # line is a number a verdict is computed from, where a misread has to be
        # outvoted; an address is read by a driver deciding whether they
        # recognise the job, and the failure that matters is not seeing one at
        # all.
        merged['places'] = list(self.places) or (parsed.get('places') or [])
        # ...and the two ends re-derived from that list, not left as whichever
        # frame happened to be last read them.
        #
        # The line above exists because "an address is exactly the field a
        # single frame loses", and then `pickup` and `dropoff` were still
        # whatever dict(parsed) copied off the losing frame. A card whose map
        # was read three times and lost on the fourth merged with BOTH
        # addresses in `places` and None in both ends — measured on
        # 'Jamboreeton Blvd, Ivyhame' / 'N Vosk Pkwy NW, Ivyhame'. Those two
        # fields are what the journal row stores, what map.html pins, and what
        # the stacking advice asks sameArea() about, so the window's whole
        # reason for keeping the addresses stopped at the field nothing uses.
        #
        # The parser's own rules are called rather than restated, as with
        # to_pickup below: find_dropoff carries the refusal for a card that
        # prints "Customer dropoff" and no address, and a second copy of a
        # refusal is a second thing to get wrong.
        #
        # `text` is deliberately NOT passed, and the refusal it carries is
        # supplied separately instead.
        #
        # Not passing it is right: find_dropoff would search the merged text for
        # each place, and the merged text is ONE frame's while `places` is the
        # union of all of them — so a place another frame contributed is simply
        # not in that string, the search returns -1, and the guard that would
        # have refused it does not fire. find_dropoff says as much itself.
        #
        # But the earlier version of this comment went on to claim the refusal
        # had already done its work, "a frame that saw 'Customer dropoff'
        # contributed no dropoff to `self.places`" — and that is false. The
        # places list is find_places() output, which has no refusal in it; the
        # refusal lives in find_dropoff, behind the `text` being withheld here.
        # Measured: a delivery card reading "Customer dropoff" whose crop caught
        # a street off the map behind it parses per-frame to dropoff None and
        # merged to 'Lake Dr SE, Harrowen' — a destination the card explicitly
        # declined to give, written to the journal, pinned on the map, and
        # handed to sameArea() as the answer to whether a second job sends the
        # driver backwards.
        #
        # So the refusal is carried across the window on its own, as a union
        # like the places are. See `self.end_refused`.
        #
        # ...and the card's own statement of which of them is which travels
        # with the list, because it is the one fact the merged view cannot
        # re-derive: which leg a name sat against is a property of a FRAME, and
        # by here there is no frame. The sentinel is flattened to None on the
        # way out — a name two frames disagreed about is one the layout does
        # not settle, and the older rules take it from there.
        # The `or` on the line above falls back to this frame's own list when
        # the window has none, so the ends have to fall back with it or they
        # would describe a different list than the one they are beside.
        # self.place_ends, with no fallback to the frame's own list: _merged is
        # only ever reached after every one of this frame's places has been
        # merged in, so the window's list is non-empty whenever the frame's is.
        # The fallback was a branch no input could reach.
        _raw = self.place_ends
        _ends = [e if e in (0, 1) else None for e in _raw]
        merged['placeEnds'] = _ends
        # The card outranks the count wherever the CARD has spoken, and it
        # speaks two ways about the start: the layout, which place_ends reads,
        # and the brackets, which are how a card names a shop. find_pickup's
        # own docstring puts it as "a shop is what the card brackets".
        #
        # Row 480 is why the second one is here. Seven of its eight frames read
        # one name; the eighth read both and put the street first, so the count
        # had exactly one voter and followed it — publishing the street as the
        # pickup and `MRR's Deli (3055 North Main Street …)` as the customer's
        # address, on a delivery that plainly starts at the deli. One frame's
        # ORDERING is an inference; the brackets are something the card printed.
        _by_card = OP.find_pickup(merged['places'], _ends)
        merged['pickup'] = _voted_end(
            self.pickup_votes, merged['places'], _by_card,
            _ends.count(0) == 1
            or bool(_by_card and OP.PLACE_IS_A_SHOP.search(_by_card)))
        merged['dropoff'] = (None if self.end_refused
                             else _voted_end(
                                 self.dropoff_votes, merged['places'],
                                 OP.find_dropoff(merged['places'], None, _ends),
                                 _ends.count(1) == 1,
                                 not_this=merged['pickup']))
        # ...and the merged pickup's door, off whichever frame read it, by the
        # merged pickup's own index — not whichever frame came last, which
        # `dict(parsed)` would hand on, and not a door read under a name the
        # window no longer calls the start. Map view searches it for the pin
        # (live.html mapWants), and a door that came and went with the frames
        # would move the pin's search under the driver with every read.
        _pk = merged['pickup']
        merged['pickupLine'] = (self.pickup_lines.get(merged['places'].index(_pk))
                                if _pk in merged['places'] else None)
        # ...and every store's door by the merged list's own index, [] when no
        # frame read one — what a frame alone gives on a card that is no stops
        # card. Built here, beside `places`, so the two stay one length.
        merged['placeDoors'] = ([self.place_doors.get(i) for i in range(len(merged['places']))]
                                if self.place_doors else [])
        # ...and WHY there is none, which is not the same fact and is the one
        # the driving screen needs.
        #
        # A missing destination has two causes that look identical downstream.
        # The card printed "Customer dropoff" and no address, which is Uber
        # saying the address exists and you may not see it yet — and one tap on
        # the phone reveals it. Or the reader simply found nothing, and there
        # is nothing to reveal.
        #
        # Only the first is a state where ⌖ Dropoff does anything, and a
        # control that asks to be pressed for no gain is worse than one that
        # says nothing. Carried rather than recomputed from the merged text:
        # the refusal is a union across the whole window — one frame of five
        # can be the one that caught the words — and a second derivation off
        # whichever text survived the merge would disagree with this one.
        merged['endRefused'] = self.end_refused
        # Voted the same way, and for the stronger reason: this one *is* the
        # duration. _consensus takes the majority and breaks a tie with the
        # larger value, which for minutes-since-midnight is the later deadline —
        # more minutes, a lower rate, the cautious side. It also stops a frame
        # that mangled the deadline to nothing from erasing one the window
        # already saw, which today drops the card to incomplete and blanks a
        # verdict that was correct a frame ago.
        merged['deliverBy'] = (_consensus(self.deadlines) if self.deadlines
                               else parsed.get('deliverBy'))
        merged['legs'] = len(used)
        merged['legDetail'] = merged_legs
        # Re-derived from the merged legs rather than inherited from whichever
        # frame happened to be last, for the same reason legDetail itself is:
        # the window is what knows the whole card. The parser's own rule is
        # called rather than restated — a second copy of a refusal is a second
        # thing to get wrong, and this one decides whether a distance between
        # two jobs exists at all.
        approach = OP.to_pickup(merged_legs)
        merged['toPickupMinutes'] = approach['minutes'] if approach else None
        merged['toPickupMiles'] = approach['miles'] if approach else None
        # A total is the whole journey in one line, so one of them is a complete
        # picture where one ordinary leg is only ever half of one.
        merged['hasTotal'] = bool(totals)
        # The parser's own rule, called rather than restated. Restated, it went
        # stale: this copy had no deadline clause, so every delivery card that
        # gives "Deliver by 7:15 PM" instead of a duration parsed as complete
        # and came back out of here incomplete — no verdict, no journal row,
        # nothing on screen, for a whole shape of offer.
        merged['complete'] = OP.is_complete(merged['pay'], merged['minutes'],
                                            merged.get('deliverBy'))
        merged['mergedFrom'] = self.samples
        merged['episode'] = self.episode
        # The window's payout, which point_lost may have put back under a
        # frame that lost its point.
        merged['pay'] = self.key
        merged['payPoint'] = self.key_point
        # See reset(): true only while this episode was started by a card that
        # replaced another paying the same, which is the case the journal cannot
        # see for itself.
        merged['newCard'] = self.new_card
        # What the card said it was, kept once any frame has seen it. The chip
        # sits at the top and a frame can miss it, so this is a union across the
        # window in the same way the legs are.
        if parsed.get('shop'):
            self.shop = True
        merged['shop'] = True if self.shop else None
        # ...and whether it is Uber's add-on (OP.is_addon), kept the same way
        # and for the same reason: the plus signs are one character each, and
        # a frame that lost them is not evidence the card never printed them.
        if parsed.get('addon'):
            self.addon = True
        merged['addon'] = bool(self.addon)
        # ...and the ride product (OP.ride_product), the first name any frame
        # read: it sits on the top line, which a frame scrolled a little
        # further loses, and a frame that lost it says nothing either way.
        if self.product is None and parsed.get('product'):
            self.product = parsed.get('product')
        merged['product'] = self.product
        # True when the window supplied a leg this frame did not see, which is
        # the whole reason for keeping one.
        merged['grew'] = len(used) > len(parsed.get('legDetail') or [])
        return merged


def point_lost(plain, pointed, parsed):
    """Whether `plain` is `pointed` with its decimal point lost — "$710" for
    "$7.10", one card read twice — and only that can be the card.

    The owner's snap of 20 Nov: a DoorDash card read "$710 incl. tips" on five
    frames and "$7.10 incl. tips" on one, every other figure alike. The
    window is keyed on the payout, so the clean frame opened a window of its
    own and the next lost-point frame closed it again: the panel showed $7.10
    for one read and CHECK THE PAY over $710 on the rest. Both figures are
    printed over the card's label, so neither `payLabelled` nor
    OP.pay_is_printed can choose; the point can. A frame that read it saw
    more of the figure than one that did not, which is how every other
    one-way signal here is unioned (isTotal, labelled, end_refused).

    Only that shape: the same digits, the point read in one (`payPoint`, a
    figure of its own, never a join) and in no figure of the other, a
    hundred times apart to the cent. And only where the lost-point figure
    cannot be true over this frame's minutes and miles (OP.doubt) while the
    other can: "$25" read beside a stray "$0.25" is not folded, and neither
    is a figure both could be. So this can only ever lower a payout, to the
    one the card printed, and never price one OP.doubt refuses: a "$710" no
    frame read with its point is CHECK THE PAY as before.
    """
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) and v > 0
               for v in (plain, pointed)):
        return False
    # Whole dollars on one side, and the same digits in cents on the other.
    if round(plain * 100) % 100 or round(pointed * 100) != round(plain):
        return False
    minutes, miles = parsed.get('minutes'), parsed.get('miles')
    return (OP.doubt(plain, minutes, miles) is not None
            and OP.doubt(pointed, minutes, miles) is None)


def _voted_end(votes, places, fallback, card_spoke, not_this=None):
    """The entry of `places` most frames called this end, or `fallback`.

    Defined beside _consensus and deliberately not built on it: that one takes
    the larger of two tied NUMBERS, on the argument that OCR drops digits
    rather than adds them, and there is no larger of two addresses.

    The vote only speaks when it speaks clearly. A unique winner is the answer;
    no votes at all, or two entries tied, and the old rule decides — which is
    find_pickup/find_dropoff over the union, narrowed by place_ends. That rule
    is right about a single frame's list and only guesses about a union, so
    this narrows how often it has to guess rather than replacing it.

    Why a vote is safe here when the places list itself must not be voted on:
    the list is a union because an address is the field a single frame loses,
    and one frame seeing it has to be enough. One frame's vote is still enough
    here — with nothing to outvote it, it is the unique winner. What the vote
    removes is only the case where frames disagreed and the LAST one to arrive
    won for no better reason than arriving last.
    """
    # The card's own layout outranks the count, but only where it SETTLES the
    # question. place_ends is a union across the window, so it can carry a
    # statement from a frame that read the map cleanly while the frames doing
    # the voting never saw it — and a card saying which end a name is beats any
    # number of frames inferring it from position. Measured: letting the vote
    # override it contradicts the layout on 2 more starts than the rule it
    # replaced, which is the one thing this change must not do.
    #
    # `card_spoke` is therefore "exactly one name is marked this end", not "any
    # is". Two names both printed at the trip's end is two FRAMES disagreeing
    # about what that end says, not a card naming two destinations, and the
    # union's own order is what picks between them today — which is the fault
    # this function exists for. Where the layout does not settle it, the count
    # does. This is the same distinction _CONTRADICTED draws one name at a
    # time.
    if card_spoke:
        return fallback
    if not votes:
        return fallback
    best = max(votes.values())
    winners = [i for i, n in votes.items() if n == best]
    if len(winners) != 1:
        return fallback
    at = winners[0]
    won = places[at] if 0 <= at < len(places) else fallback
    # ...and a job does not end where it starts, which find_dropoff enforces
    # outright — "the commonest wrong answer the parser gave, and the reason a
    # map of these rows could not be drawn". A count knows nothing about the
    # other end, so it has to be told: two tallies with the same unique winner
    # published one name as both ends of the journey on 5 of the owner's 1,166
    # rows, and the fallback is asked instead. If that agrees with the start
    # too then the card gave one name and no second end, which is None rather
    # than a repeat.
    if not_this is not None and won and OP.same_place(not_this, won):
        # ...and if the older rule agrees with the start too, the card gave one
        # name and no second end, which is None rather than a repeat.
        #
        # No row of the owner's 1,166 reaches this line and no test can make it:
        # find_dropoff already refuses the start IT computed, so the two answers
        # can only collide when the count overrode that start, and then the
        # count has a winner and this branch is not taken. It is kept because it
        # is reachable in principle - the two rules can pick different starts -
        # and because what it prevents is publishing one place as both ends of a
        # journey, which is the thing this whole clause exists to stop.
        if fallback and OP.same_place(not_this, fallback):
            return None
        return fallback
    return won


def _consensus(values):
    """The value seen most often, and the larger one when opinion is split.

    Two arguments, and they agree. OCR disagreements here are usually a digit
    dropped rather than added, so of two equally popular readings the *larger*
    is the one that was not corrupted — "23 min" misread as "3 min", never the
    reverse. And a tie is a coin toss, so it should land on the side that costs
    nothing to be wrong about: more minutes is a lower $/hr, and more miles is
    more running cost and a lower $/mile, so the larger reading is the one that
    understates the offer.

    This used to take the smaller value, on the stated grounds that a shorter
    time "makes the offer look worse, not better". It does the opposite —
    $/hr is pay over time, so the shorter time is the *flattering* one — and it
    also contradicted the dropped-digit premise it was written under. A single
    frame reading "23 min" as "3 min" tied one-all and won: a $20.51/hr PASS
    was reported as $93.38/hr, the strongest ACCEPT of the shift.
    """
    if not values:
        return 0
    # A tally ({value: frames}, see reset) is the counts already.
    if isinstance(values, dict):
        counts = values
    else:
        counts = {}
        for v in values:
            counts[v] = counts.get(v, 0) + 1
    best = max(counts.values())
    return max(v for v, c in counts.items() if c == best)


def _tally(counts, value):
    """One more frame read `value`. See reset: every vote is a tally."""
    counts[value] = counts.get(value, 0) + 1


def _values(pairs):
    """The tally of distances out of `lone_miles`' tally of (miles, decimal)
    pairs, in the order each distance was first read."""
    counts = {}
    for (value, _), n in pairs.items():
        counts[value] = counts.get(value, 0) + n
    return counts
