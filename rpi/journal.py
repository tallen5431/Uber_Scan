"""Keep what the scanner read, so a shift can be argued with afterwards.

The verdict on screen answers one question — take this or not — and then it is
gone. The questions that need a season of offers behind them cannot be answered
that way: what a typical offer round here actually pays, whether an hour of
Saturday evening is worth more than an hour of Tuesday lunchtime, whether shop
orders earn their shopping time, and whether the target in the config is the
right line to be drawing at all.

So every offer the scanner is confident about gets a line in a file. One JSON
object per line, appended, never rewritten.

A reading can improve after the scanner is first confident about it — a leg
arriving late, an item count two frames behind — and that is worth keeping
rather than hiding. So a better reading of the same card is appended as a
further row carrying the same `id`. **Anything reading this file takes the last
row of each id.** Nothing is ever edited in place, which is what makes the file
safe to append to from a process that can be killed at any moment.

The web side appends here as well — which offers the driver took, and which ones
to hide — and it does it the same way, by adding a line rather than rewriting
one. Those rows carry a `kind`; an offer never does. That is the whole of the
distinction, and it is what lets two processes write one file without either
needing to know when the other is running.

Three things this deliberately does not do:

  * it does not record what the driver decided. The scanner cannot see the
    Accept button being pressed and must never touch it, so an accept column
    here would be a guess presented as a record.
  * it does not record the OCR text. The useful part is parsed into numbers and
    into `places`; what is left is map furniture. The reader's text stays in the
    log, where it is transient.

    `places` is a deliberate exception to what this paragraph used to say, made
    at the driver's request and worth stating plainly. Without somewhere named,
    an offer read months ago is a row of figures that cannot be matched to any
    job a person remembers — which makes the record hard to check, and checking
    it is the entire point. So the merchant behind a "Pickup" label, and the
    address printed after a leg, are kept: only what the card printed, only
    against an anchor the card also printed, never free text off the map.

    It is a real trade. This is a record of where the driver was and when, it
    lives on a card in a vehicle, and it is copied to a machine at home. Setting
    `"keepPlaces": false` alongside the other settings turns it off: no places,
    and no position either — `lat`, `lon` and the five `gps*` fields beside
    them (see fix_fields) — and nothing else in this file changes. Until the
    position went too, this paragraph said the record of where the driver was
    could be turned off while every row went on carrying the coordinate the
    rig's GPS gave. The Trip Planner rows server.js writes follow it
    too (the scanner says `keep` on the planner line); the ⌖ mark and pair rows
    server.js writes do not yet, which README.md names as open.
  * it does not fail. A full card, a read-only filesystem or a missing directory
    costs the journal and nothing else: the scanner exists to read offers, and
    it keeps reading them.
"""

import json
import os
import re
import sys
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import offer_parser as OP                                     # noqa: E402

# What a week of driving writes to this file — measured, and the one place any
# other file in the repository takes the figure from.
#
# The real week's 1,166 offers, replayed from their own frames (`week.csv`'s
# `scans` column, read with json.loads) through the real OfferAccumulator,
# rate() and OfferLog.consider, offering only ready readings and taking
# `settled` the way scan_pi.py takes `stable` — the merged reading holding still
# across two reads: 3,265 rows, 2.8 rows an offer, 5,718,962 bytes, 5.7MB. The
# busiest day of that week, 435 offers, wrote 2.3MB on its own.
#
# A floor, not an average: a replay has only the texts each row kept — two to
# eight, de-duplicated — rather than every read the car made, and it writes no
# `seen`, `screen`, `promo`, `pair`, `mark` or `up` rows. Before this, twenty-one
# places in the repository gave the journal's size, with six figures between
# them and none measured: a year was "a few" or "single-digit" megabytes in this
# file and rpi/README.md, 19MB in sync.py, server.js, live.html, rpi/README.md
# and rpi/test_sync.py, 20MB elsewhere in server.js, and 68MB in `last()` below
# and four places that quoted it — past the cap, so this file contradicted
# itself about whether its own backstop can fire — while tools/install-sync.sh
# put a shift at 50kB. The one measured figure sat in a comment in
# rpi/test_sync.py. The real year, at 52 of these weeks, is 297MB: nearly
# sixteen times the 19MB.
#
# The week's five zone prompts went through that replay as offers. Their bonus
# is refused as a payout now (OP.PAY_IS_PER_ORDER), and replayed the same way on
# the code before and after that change they were 10 rows and 12,494 bytes of
# it, 0.2%. 5.7MB stands, and the figure below is left as it was measured.
#
# Quoted as "5.7MB a week" everywhere else, pointing here; rpi/test_lint.py
# holds every one of them to this number and refuses the wording it replaced.
WEEK_BYTES = 5718962

# A backstop, not a retention policy, and it fires at most every twelve weeks.
# At WEEK_BYTES the cap is 11.7 weeks of driving — at least four rolls a year,
# WEEK_BYTES being a floor, so a real rig rolls sooner and more often —
# and there is nothing to be gained by throwing any of it away. It exists so
# that a bug writing on every frame instead of every offer cannot quietly fill
# the card: past the cap the live file is moved aside and a fresh one started.
# Every roll is kept — `.1` is the newest, `.2` the one before it — because the
# alternative, which this did for a while, is that the second roll silently
# deletes the first.
MAX_BYTES = 64 * 1024 * 1024

DEFAULT_PATH = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                            'journal.jsonl')

# How recent the last row has to be for it to still be describing the card in
# front of the camera. The scanner is restarted with a backoff when it dies, and
# a card sits on screen far longer than that — without this, coming back mid
# offer records it a second time under a new id.
RESUME_WINDOW_MS = 90 * 1000

# How many cards back one may come from and still keep its id. See
# OfferLog._returning.
#
# The driver pages through offers, and a card he paged away from comes back:
# on the 12 Oct shift 9 cards were each filed under two ids, and in 8 of them
# another offer had been on screen in between. OfferLog only ever remembered
# the card in front of it, so the card that came back was a stranger and got a
# new id — one offer counted twice in every median on the offers page.
#
# The window above is what bounds this; the number only bounds the memory.
# Replayed through consider() over every offer on file that carries its
# fingerprint (5,199 ids, 27 Aug to 12 Oct), the old rule reproduces every id
# and this one re-adopts 288 of them: remembering 4 cards catches 282, 8
# catches 288, and 16 catches nothing 8 does not. The most cards between a card
# and its return was 8, on 25 Sep, 77 seconds apart.
RECENT_CARDS = 8

# How long after the card's last believable reading a reading of the SAME card
# with another payout may still correct it, rather than be filed as an offer
# of its own. See OfferLog.on_record.
#
# The 17 Nov Boost+ card is the shape (the owner's snaps, 19:00): the first
# reads came while it slid up, and a read that misses or misreads the headline
# locks as readily as one that holds it — two frames of one read agree with
# each other — so the first row of an offer can carry a figure the card does
# not lead with. The reads after it, of the same card with the headline in the
# box, then held $9.09; under the payout-is-identity rule above they were a
# second offer, and the first stayed in the journal as one too. Twenty seconds
# is a card on screen being re-read on the verify beat (VERIFY_MAX 6s, a read
# 2.3s on the rig): long enough for a slow second look, far shorter than a
# card paged away from and back (RESUME_WINDOW_MS), which is _returning's.
CORRECT_WINDOW_MS = 20 * 1000

# Bounds for a row that looks like a real ride rather than a fare summary or a
# receipt left on the screen. Deliberately tighter than parse()'s own limits,
# which are set to keep noise out of a spoken verdict, not to keep junk out of a
# year of data. Nothing is dropped for failing these — a missing offer makes a
# driver wonder what else is missing — it is flagged so it can be filtered.
# The bounds themselves now live beside the verdict, in offer_parser, because
# the verdict is the place they matter first: a reading that cannot be true
# should never have been shown as an ACCEPT, and flagging it here only helps
# whoever reads the file afterwards. They are imported rather than repeated so
# the two can never drift into disagreeing about what a real offer looks like.
SANE_PAY = OP.SANE_PAY
SANE_MINUTES = OP.SANE_MINUTES

# How long after a card reached the file a payout-free screen can still be said
# to have followed it.
#
# The one thing the rig cannot see is whether the driver pressed Accept, and
# the evidence for it is on the screen the phone goes to afterwards: a
# navigation screen carrying "Deliver to <name>", a turn instruction and a
# speed limit, and no payout and no Accept button anywhere on it. Nothing on
# file says what one of those reads as through this camera at night, so no
# recogniser can be built and none can be invented from a screenshot. These
# rows are the corpus, and this is the bound on how far from a card one may be
# collected.
#
# Three minutes is generous on purpose and is still a bound. An accept happens
# inside the card's own countdown, so the screen that follows it is seconds
# away, not minutes; the window exists for the other case, a driver who stops
# scanning and comes back an hour later to a phone showing something. Without
# it that screen would be filed against a card from an hour ago, which is a
# pairing the data does not support and the shape this collection is for.
SCREEN_WINDOW_MS = 180 * 1000

# How long the same zone prompt goes unrecorded after it has been recorded once.
# See note_promo.
#
# The prompt is not a card, so nothing paces the reads of it the way the verify
# beat paces a card's — it is read whenever the picture moves, and the map
# behind it moves the whole time the car does. Without a bound a prompt left up
# for a few minutes of driving is a row per read in a file that is only ever
# appended to.
#
# Five minutes, against the week's own prompts. The two closest that offered
# the same bonus were 10.8 minutes apart (rows 74 and 100, both Telby, both
# $1.00/order) and were two prompts, not one: the first ran until 5:29 PM and
# the second until 7:29 PM, so they are told apart by PROMO_ENDS below and the
# window never has to. The closest pair that were the same prompt — same bonus,
# same end — were 20.7 minutes apart (rows 71 and 74). A window under 10.8
# minutes would have kept all five as five rows even keyed on the bonus alone;
# this one is under half of that. A prompt still up past it is written again,
# once per window, which is the bound.
PROMO_WINDOW_MS = 5 * 60 * 1000

# When the zone's bonus runs out, as the prompt prints it straight after the
# bonus: "+$1.00/order until 8:20 PM". Part of what makes two prompts the same
# prompt. See note_promo.
#
# The bonus alone does not say it. Rows 74 and 100 on the owner's week are the
# same zone (Telby) offering the same +$1.00/order, 10.8 minutes apart, and they
# are two prompts: one until 5:29 PM, the next until 7:29 PM. Keyed on the bonus
# alone, two such prompts inside the window would have been one row with nothing
# saying the second was ever asked. The end time read the same on every one of
# the 29 frames of the five prompts on file — `5:29 PM`, `5:29 PM`, `7:29 PM`,
# `8:20 PM`, `3:10 AM` — so it splits no prompt that the bonus kept whole.
#
# Only the printed grammar, digits and AM/PM. A frame whose end time does not
# read has the bonus alone for its key, and is written as a prompt of its own;
# that is a row too many, in a kind nothing reads, rather than a prompt lost.
PROMO_ENDS = re.compile(r'\s*until\s*\d{1,2}\s*:\s*\d{2}\s*[ap]\s*m\b',
                        re.IGNORECASE | re.ASCII)

# How much of the tail to read at a time when walking backwards for the last
# offer. Big enough that the ordinary case — an offer within a few rows of the
# end — is one read, small enough that a file with a very long run of
# annotations on it is not pulled into memory whole, which is the thing the
# backwards walk exists to avoid.
_TAIL_BLOCK = 64 * 1024

SCHEMA = 1


def _ends_mid_line(fh):
    """True when the file already has bytes and the last one is not a newline.

    Asked of the handle that is about to append, so there is no window between
    the check and the write. Costs one seek and one byte read per row, which is
    once or twice per offer.
    """
    try:
        if fh.tell() == 0:                 # opened 'a', so this is the end
            return False
        with open(fh.name, 'rb') as peek:
            peek.seek(-1, os.SEEK_END)
            return peek.read(1) != b'\n'
    except (OSError, ValueError):
        # Cannot tell — and guessing "yes" would put a blank line before every
        # row on any platform where that fails. The reader skips blank lines,
        # but a file that grows a stray newline per offer is worse than the
        # rare torn tail this is guarding.
        return False


def now_ms(now=None):
    """Epoch milliseconds, matching what the web side already timestamps with."""
    return int((time.time() if now is None else now) * 1000)


class Journal:
    """Append-only storage. Never raises into the scan loop."""

    def __init__(self, path=DEFAULT_PATH, cap=MAX_BYTES):
        self.path = path
        self.cap = cap
        self.written = 0
        self._error = None
        self._said_at = None
        # Lines the last rows() read could not parse. Set by rows(); zero
        # before anything has been read, which is different from "none found"
        # only in that nobody has looked yet.
        self.torn = 0
        # ...and why the last read gave up entirely, if it did. None means the
        # rows handed back are the rows there are; a string means they are not,
        # and nothing may be concluded from their number.
        self.unreadable = None

    def append(self, row):
        """Add one row. Returns True if it reached the disk.

        Opened and closed per row rather than held open: this runs once or twice
        per offer, so a kept handle would sit idle for minutes, and a file that
        is closed is one that survives the process being killed mid-shift with
        nothing buffered. 'a' is O_APPEND, so two scanners briefly overlapping
        during a restart interleave whole lines instead of corrupting each
        other — a row is a few hundred bytes, well inside the size at which a
        single append is atomic.
        """
        line = json.dumps(row, sort_keys=True) + '\n'
        try:
            self._roll_if_huge()
            with open(self.path, 'a') as fh:
                # Start a fresh line if the last one never finished.
                #
                # A power cut mid-write leaves a partial line with no newline on
                # it — one lost row, which the reader skips and which this file
                # is built to tolerate. Appending straight onto that stub fuses
                # it to the next row and loses that one too, silently and for
                # good: the reader sees one unparseable line and skips it, and
                # the offer that was written after the car came back never
                # existed. One torn row is the cost of a power cut; two is a
                # missing byte.
                if _ends_mid_line(fh):
                    fh.write('\n')
                fh.write(line)
                # ...and on the card before this says it landed. Closing a file
                # hands its bytes to the page cache, not to the SD card: with
                # ext4's delayed allocation an appended row can wait for
                # writeback, up to the kernel's 30 s dirty expiry and its 5 s
                # writeback beat (defaults, not measured on the rig), so a
                # power cut — the car switched off — lost every row of the last
                # half minute, with `landed` already saying they were kept.
                # Per row rather than once a second: a bound needs a timer or a
                # loop hook for the row nothing follows, and still loses up to
                # its second. Measured on the development box's ext4 disk:
                # 0.21 ms median a row, 0.33-0.44 ms p90, 6 ms worst of 300,
                # against 0.008 ms without; the Pi's card is not measured. The
                # wear is one small synced write per row, and the busiest day
                # on record is about 1,300 rows (WEEK_BYTES' busiest day over
                # its 1,752-byte row).
                fh.flush()
                os.fsync(fh.fileno())
            self.written += 1
            self._error = None
            return True
        except Exception as e:
            self._complain(e)
            return False

    def failing(self):
        """Why this journal is not working right now, or None.

        `_complain` puts the reason in the log, which is the right place for it
        and the wrong one for the only person who can act on it. The driver is
        looking at an 800x480 panel in a moving car and has never opened
        `journalctl`. A read-only SD card is the classic Pi failure, it is
        completely silent, and everything above it goes on working: the rig
        reads the card, prices it, speaks the verdict and paints a green ACCEPT
        while the one artefact that cannot be regenerated takes none of it.

        Cleared by the next append that lands, so this is the state now and not
        a scar. A failed READ leaves it set until an append succeeds, which is
        the right way round — an append happens within a card or two of any
        offer, and saying so a little too long beats swallowing it.

        A journal that has never been written is not failing. A missing file is
        the normal state of a fresh rig and append() creates it; rows(), last()
        and count() all return empty for it without complaining, so nothing
        here fires before there is something to report.
        """
        return self._error

    def rows(self, limit=0):
        """Stored rows, oldest first. Unreadable lines are skipped, not fatal.

        Reads the whole file. The live file is at most MAX_BYTES — about
        twelve weeks at WEEK_BYTES' 5.7MB a week — it is read at startup and on
        request rather than in the scan loop, and it
        is the only version of this that stays correct when a line is not the
        length it was assumed to be — a power cut mid-append leaves exactly
        that.

        How many were skipped is left in `self.torn`, because skipping them is
        right and saying nothing about them was not. This file cannot be
        regenerated and there is no second copy of a line: a row that will not
        parse is an offer that is simply gone. One is what a power cut costs and
        `append` above says so. A number that grows is a card beginning to fail,
        which is worth knowing while a backup can still save what is left.

        Read as BYTES, and decoded one line at a time. That is not a detail.

        Opened as text, the decode happens for the whole file at once, so a
        single bad byte anywhere in it raises UnicodeDecodeError out of the
        iteration and the handler at the bottom throws away every row already
        parsed — measured on a five-row file with one byte flipped: four lines
        still perfect JSON, and rows() handed back NONE of them, with `torn`
        reporting the file as whole. One failing card sector cost the entire
        journal, and said nothing.

        server.js reads the same file the other way — buffers split on the
        newline byte, each piece decoded on its own — and on that same file it
        keeps the four and counts the one. Two readers of one file disagreeing
        about what is in it is the fault this project keeps finding; this is
        the side that was wrong.

        `self.unreadable` is the other half. A file that cannot be opened at all
        is a different thing from a file with nothing in it, and a caller that
        cannot tell them apart will back up an empty journal and call it a
        success — sync.py did exactly that, stamping the copy as fresh.
        """
        self.torn = 0
        self.unreadable = None
        try:
            if not os.path.exists(self.path):
                return []
            out = []
            with open(self.path, 'rb') as fh:
                for raw in fh:
                    # `replace`, so a bad byte becomes a character that will not
                    # parse rather than an exception that ends the read. The
                    # cost of a corrupt byte is then its own line and no other.
                    line = raw.decode('utf-8', 'replace')
                    stripped = line.strip()
                    if not stripped:
                        continue
                    try:
                        row = json.loads(stripped)
                    except ValueError:
                        # The row being written RIGHT NOW is not a torn row. It
                        # has no newline on it yet because the scanner is still
                        # appending, and counting it would report a fault on
                        # every busy shift. It becomes a complete line either
                        # way: append() terminates a stub before writing the
                        # next row, so a real casualty is counted the moment the
                        # car comes back.
                        if line.endswith('\n'):
                            self.torn += 1
                        continue
                    if isinstance(row, dict):
                        out.append(row)
                    elif line.endswith('\n'):
                        # Parsed, and not a row. Same silence, same cost.
                        self.torn += 1
            return out[-limit:] if limit else out
        except Exception as e:
            # The file itself: missing permissions, a disappearing mount, an IO
            # error off the card. Not "there are no offers", and a caller that
            # reads it as that will report a backup of nothing as a success.
            self.unreadable = str(e)
            self._complain(e)
            return []

    def last(self):
        """The final *offer*, or None.

        Not simply the last line. The web side appends annotations here too —
        what the driver accepted, what they hid — and those carry a `kind` while
        an offer does not. Handing one of those back would have the scanner
        resume from an annotation on restart and record the card in front of it
        a second time, which is the one thing resume() exists to prevent.

        Read backwards from the end rather than forwards from the start. The
        old version built every row in the file into memory to look at the last
        one: on a file of 40,000 rows and 68MB — a live file just past the cap,
        which at WEEK_BYTES is about twelve weeks of driving and not the year
        this used to call it — that is 287ms and 68MB
        of Python objects, at every startup, on a Pi, to answer one question
        about the tail. The watchdog restarts the scanner mid-shift, and every
        restart paid it.

        The block reading is where this kind of rewrite goes wrong, so it is
        written for the three cases that break it and `test_journal.py` holds it
        against the old implementation on each. A row may STRADDLE the boundary
        between two reads, so the first fragment of each block is carried
        forward rather than parsed — parse it and half a row is either lost or
        read as a row of its own. A file may have NO TRAILING NEWLINE, so the
        final fragment is a whole row and must not be discarded. And the tail
        may be a long run of ANNOTATIONS, which is the ordinary case after a
        shift of marking offers, so the walk keeps going back through blocks
        until it finds something that is not one.
        """
        try:
            if not os.path.exists(self.path):
                return None
            with open(self.path, 'rb') as fh:
                fh.seek(0, os.SEEK_END)
                pos = fh.tell()
                held = b''
                while pos > 0:
                    step = min(_TAIL_BLOCK, pos)
                    pos -= step
                    fh.seek(pos)
                    held = fh.read(step) + held
                    parts = held.split(b'\n')
                    # Everything but the first piece is a whole line. The first
                    # is only whole once the read has reached the start of the
                    # file; until then it is the far half of a straddling row.
                    #
                    # Belt and braces rather than load-bearing, and worth saying
                    # which: reading backwards, that first piece is a PREFIX of
                    # a line, and no prefix of a JSON object parses as one —
                    # checked over every cut of a real row. What a fragment can
                    # do is parse as something that is not a row at all ("123",
                    # "null"), which is what the isinstance below refuses. Skip
                    # both guards and the walk still answers correctly; skip the
                    # isinstance alone and it can hand back an integer.
                    whole = parts if pos == 0 else parts[1:]
                    for chunk in reversed(whole):
                        chunk = chunk.strip()
                        if not chunk:
                            continue
                        try:
                            row = json.loads(chunk.decode('utf-8', 'replace'))
                        except ValueError:
                            continue
                        if isinstance(row, dict) and not row.get('kind'):
                            return row
                    held = b'' if pos == 0 else parts[0]
            return None
        except Exception as e:
            self._complain(e)
            return None

    def count(self):
        """How many rows the file holds, without building one of them.

        The startup line says how many offers are on record, and it used to ask
        `len(rows())` — which is the same 68MB the walk above exists to avoid,
        paid a second time in the same second. Lines rather than parsed rows,
        because the question is how many were written and a line that will not
        parse was still written.
        """
        try:
            if not os.path.exists(self.path):
                return 0
            n = 0
            # Binary, like rows() — and for the same reason, which this had
            # not been given. A bare open() decodes strictly inside the `for`,
            # so ONE byte that is not valid UTF-8 raises out of the loop, the
            # blanket except below catches it, and this answers 0 for a file
            # holding a year of work. rows() already opens 'rb' and decodes per
            # line with `replace` precisely so a bad byte costs its own line
            # and no other; the same question was being answered two ways in
            # one class, and the two drifted by the whole file.
            #
            # Counting needs no decode at all: the question is how many lines
            # were written, and a line that will not parse was still written.
            #
            # What reached the driver is the part that matters. The except
            # below calls _complain, which sets self._error, which failing()
            # reads and the panel prints as "Offers are NOT being saved" — the
            # one notice this project added so a driver would know the
            # irreplaceable file had died. Over a corrupt byte it fired while
            # every write was succeeding, and a later append did not clear it,
            # because the next count() raised again and set it straight back.
            # Measured on the five-row fixture test_journal.py already ships:
            # rows() 3, count() 0, failing() set before AND after a successful
            # append.
            with open(self.path, 'rb') as fh:
                for raw in fh:
                    if raw.strip():
                        n += 1
            return n
        except Exception as e:
            self._complain(e)
            return 0

    def _roll_if_huge(self):
        """Start a fresh file past the cap, keeping every one that came before.

        `os.replace` overwrites, and this used to move the live file straight
        onto `<journal>.1` every time the cap was passed — so the SECOND roll
        deleted the first archive, with no exception, no complaint, and nothing
        left on disk to say it had happened. Measured on the same mechanism at a
        300-byte cap: 39 rows written, 9 still findable anywhere afterwards.

        That is the file this module's own docstring calls append-only and
        irreplaceable, and it is the failure mode of the very thing the cap
        exists for. The comment on MAX_BYTES says the cap is there so a bug
        writing on every frame instead of every offer cannot quietly fill the
        card; in exactly that case this rolled again and again and shredded
        everything behind it.

        The chain is shifted instead: `.1` becomes `.2`, `.2` becomes `.3`, and
        the live file becomes `.1`. Nothing is destroyed, `.1` stays the newest
        archive — which is what server.js stats to notice a roll — and a card
        that really is filling says so by filling, which is recoverable, rather
        than by quietly deleting a year of driving, which is not.
        """
        if not (self.cap and os.path.exists(self.path)
                and os.path.getsize(self.path) > self.cap):
            return
        # From the top down, so nothing is overwritten on the way.
        highest = 0
        while os.path.exists('%s.%d' % (self.path, highest + 1)):
            highest += 1
        for n in range(highest, 0, -1):
            os.replace('%s.%d' % (self.path, n), '%s.%d' % (self.path, n + 1))
        os.replace(self.path, self.path + '.1')
        if highest:
            # Worth saying out loud, and not through _complain: that one says
            # "could not use the offer journal", which is the opposite of what
            # happened here. The journal was used, kept, and moved aside.
            #
            # One roll is the backstop doing its job, and so is a second. At
            # WEEK_BYTES the cap is at most about twelve weeks of driving, so a
            # rig on the road all year rolls at least four times. This used to
            # call every roll after the first "worth looking at", against a
            # yearly figure nobody had measured — a false alarm three or four
            # times a year, on nothing but ordinary driving.
            #
            # So it says what the rolls add up to at the measured rate, and
            # leaves the judgement to the one person who knows how long this
            # card has been in the car. As a CEILING: WEEK_BYTES is a floor on
            # the rate (above — the replay writes no seen, screen, promo, pair
            # or mark rows), so a real rig always rolls sooner than it says, and
            # a message calling "fewer weeks than that" a fault — which this one
            # did, the first time it was given the figure — would raise the
            # false alarm it was written to retire. What is a fault is a roll
            # in days: 64MB is 29 of the busiest day measured, 2.3MB.
            weeks = self.cap / float(WEEK_BYTES)
            print('the offer journal has rolled %d times and every roll has '
                  'been kept (%s.1 through .%d). At the %.1fMB a week measured '
                  'on a replayed week, each roll is at most about %.1f weeks of '
                  'driving, so this is at most about %.0f weeks. A real rig '
                  'writes more than that replay and rolls sooner; rolls days '
                  'apart are something writing more than offers.'
                  % (highest + 1, self.path, highest + 1, WEEK_BYTES / 1e6,
                     weeks, weeks * (highest + 1)))

    # How long the same complaint stays quiet before it is said again.
    #
    # Not forever, which is what "say it once" turned into. A path that fails
    # identically on every offer — a read-only card, a directory nobody made —
    # produces exactly one line and then nothing for the rest of the shift, so
    # the evidence that the irreplaceable file is not being written scrolls off
    # a headless box's log within minutes of the failure starting. A thousand
    # repeats is a log nobody reads; one every five minutes is a log that still
    # says what is wrong when somebody finally looks at it.
    REPEAT_AFTER_S = 300.0

    def _complain(self, e):
        """Say it once, then again every few minutes for as long as it lasts."""
        message = str(e)
        # The monotonic clock: this is an interval, and on the wall clock an NTP
        # step back of an hour silenced a journal that was still failing for
        # that hour (rpi/test_journal.py, "...however the wall clock steps").
        now = time.monotonic()
        fresh = message != self._error
        due = (self._said_at is None
               or now - self._said_at >= self.REPEAT_AFTER_S)
        if fresh or due:
            self._error = message
            self._said_at = now
            print('could not use the offer journal (repeated every %d minutes '
                  'while it lasts): %s'
                  % (int(self.REPEAT_AFTER_S / 60), message))


class OfferLog:
    """Decides which readings are worth keeping, and keeps them once.

    Split out from the scan loop because every interesting part of it is an edge
    case — a card read twice, a card that improves, a card still on screen when
    the scanner restarts — and none of those can be tested through a camera.
    """

    def __init__(self, journal, keep_places=True, sees_gaps=False):
        self.journal = journal
        # Whether the caller says when the card LEFT the screen (card_left):
        # a read that saw no card, or another card, between two readings.
        # Only a caller that does may have one journey read at two payouts
        # filed as one offer (consider, 'disputed'); without that evidence a
        # second payout is a second offer, as it always was, because the cost
        # of a wrong merge is one card's readings filed under another's
        # verdict and the cost of a twin is a card counted twice. The scan
        # loop says it; a caller that only replays readings cannot.
        self.sees_gaps = sees_gaps
        # How many times the card has been seen to leave (card_left), and
        # that count when the card on record was last read as itself
        # (`record_breaks`, with `record_at` its time). A count, not a time:
        # a Pi's clock steps, and "after" across a step means nothing.
        self.breaks = 0
        self.record_breaks = 0
        # When the card on record was last read AS the card on record. Kept
        # apart from `last_at`, which a stray renews: same_card's
        # CORRECT_WINDOW_MS is measured from here, so a reading that is
        # outvoted read after read cannot hold the window open for ever.
        self.record_at = None
        # Whether to store where an offer went, and where the car was when it
        # came up. On by default because a record nobody can match to a
        # remembered job is hard to check, and checking it is the point;
        # `"keepPlaces": false` in the settings turns both off.
        self.keep_places = keep_places
        self.episode = None          # the accumulator's episode being recorded
        self.id = None
        self.seq = 0
        self.content = None
        # What the card on screen pays, as last read believably. This is what
        # says "the same card again", and it is kept apart from `content` on
        # purpose: content is every field, and it moves every time the
        # accumulator picks up another leg, which is precisely when the id must
        # not change.
        self.pay = None
        # Every address any reading of the card on screen has produced.
        #
        # Kept here as well as in the accumulator because the two have different
        # lifetimes: the accumulator's window is twelve seconds and a card sits
        # on screen for tens of them, so a window that rolls over while the same
        # card is still up starts again with nothing. The row a driver reads is
        # written from here, and a row must be able to gain an address without
        # ever losing one — the settled upgrade in consider() rebuilds the row
        # from the *current* reading, and 93 of one shift's 121 offers go
        # through that path.
        self.places = []
        # Whether this offer's row has already been superseded with a
        # settled flag. See consider(): once per offer, never per look.
        self.settled_written = False
        self.first_at = None
        self.last_at = None
        self.written = 0
        # The id of the last offer a row of which actually reached the file.
        #
        # `self.id` is assigned the moment consider() decides a reading is a new
        # card, BEFORE the append is attempted, so it says only that this
        # process has a name for the card in memory. The health line was reading
        # it as "this card is on disk": with the journal on a path that cannot
        # be written — an SD card remounted read-only mid-shift is the classic
        # Pi failure — eight cards produced eight ids, zero rows, and a status
        # line reading "8 cards seen, 8 recorded". The one counter this project
        # built to say how much the journal is missing reported zero misses at
        # the moment it was missing everything.
        #
        # A separate field rather than checking `written`, because the question
        # is about THIS card: a shift that recorded fifty offers and then lost
        # the disk still has a non-zero `written`.
        self.landed_id = None
        # The card that is still owed a screen row, as `(id, when it landed)`,
        # or None when none is. See note_screen.
        #
        # ONE field rather than three, and it is the difference between a guard
        # that can fail and a guard that cannot. Written first as a landing
        # stamp beside `landed_id` and a separate "already answered" id, it took
        # three states to say one thing, and two of the guards over them were
        # unreachable: on a fresh log the "already answered" test compared None
        # with None, came out true, and returned the right answer for the wrong
        # reason — so deleting the test that was actually about it changed no
        # behaviour at all, and nothing in the suite could tell. This says the
        # whole question in one place: set when a row reaches the file, cleared
        # when a screen has been written against it, and every path that reads
        # it has to look at the same value.
        self.screen_wanted = None
        # The last zone prompt written, as `(its bonus and when that runs out,
        # when it was written)`, or None. See note_promo. Like `screen_wanted`,
        # deliberately not restored by resume(): a scanner that comes back
        # mid-prompt writes it once more.
        self.promo_said = None
        # The cards this process has left in the last RESUME_WINDOW_MS, newest
        # last, so one the driver pages back to keeps the id it had. See
        # _returning. Not restored by resume(): a restart forgets them, and the
        # cost is what it was before this existed, one card under two ids.
        self.recent = []
        # (minutes, miles) of the last believable reading of the card on
        # screen — what the card leaves on that list beside its payout.
        self.figures = None
        # How many believable readings of the card on screen held each payout,
        # in cents, and whether any of them held it over the card's label
        # (OP's `payLabelled`). See on_record: what lets a later read of the
        # same card correct the first, and what keeps one stray read from
        # undoing that.
        self.pay_votes = {}
        self.pay_labelled = set()
        # The correction this card's rows carry once a later reading has
        # replaced the payout its first row held, as {'from', 'to', 'why'}, or
        # None. On every row of the card after it, so the newest row says it.
        self.corrected = None

    def resume(self, now=None):
        """Adopt the last row if it is recent enough to be the card on screen.

        The scanner is restarted on any crash, and its dedupe state is in
        memory, so without this it comes back to an offer it already recorded
        and records it again under a fresh id — turning one offer into two in
        every analysis that counts them.

        Returns the row adopted, or None.
        """
        row = self.journal.last()
        if not row:
            return None
        at = row.get('at')
        if not isinstance(at, (int, float)):
            return None
        # Both directions. A Pi has no real-time clock: it boots in 1970 and
        # jumps forward when the network arrives, so a row written before NTP
        # carries a timestamp decades in the future relative to the clock now
        # reading it, and a one-sided window welcomes that with open arms —
        # `now - at` is hugely negative, the test passes, and the scanner adopts
        # the identity of an offer from another era. Refusing to resume is
        # always the safe answer: the cost is one offer recorded twice.
        age = now_ms(now) - at
        if age > RESUME_WINDOW_MS or age < -RESUME_WINDOW_MS:
            return None
        self.id = row.get('id')
        self.seq = row.get('seq') or 0
        self.first_at = row.get('firstAt') or at
        self.last_at = at
        self.record_at = at
        self.record_breaks = self.breaks
        # Normalised, because this came back through JSON and JSON has no
        # tuples: the address list inside the fingerprint returns as a list and
        # would never compare equal to the tuple content_of() builds, so every
        # read after a restart looked novel and wrote a row.
        stored = row.get('content') or ()
        self.content = tuple(tuple(x) if isinstance(x, list) else x
                             for x in stored) or None
        # The addresses that fingerprint was built from, so a resumed card can
        # keep them rather than starting again with none.
        self.places = [p for p in (stored[-1] if stored
                                   and isinstance(stored[-1], list) else [])
                       if isinstance(p, str)]
        # A row the reader itself flagged as impossible is not an identity to
        # come back to; leaving the anchor empty lets the first believable
        # reading after the restart adopt this id rather than start a new one.
        self.pay = None if row.get('suspect') else row.get('pay')
        # ...and the figures it would be recognised by if the driver pages
        # away from it and back, off the same stored fingerprint. See
        # _returning. None with the payout, for the same reason.
        self.figures = (tuple(stored[1:3]) if self.pay is not None
                        and len(stored) >= 3 else None)
        # The row is on disk: that is where it was just read from. landed_id
        # was left at None, and three things ask it. same_card() said False
        # for the card still on screen, so scan_pi's pay_disagrees stopped
        # guarding it and a labelled read could not correct its payout — a
        # restart made it a second offer, the failure on_record exists to
        # end. And with settled_written left False, the next identical read
        # wrote the settled upgrade again: seq 1, 2 settled, 3 settled.
        self.landed_id = self.id
        self.settled_written = bool(row.get('settled'))
        # ...and what on_record counts with, as far as one row can say it: its
        # payout read once, over its label if the row says so. Left empty, a
        # labelled payout on record was "never labelled" after a restart, and
        # one stray labelled read replaced it at once, where the same card read
        # without the restart counted it a stray. One vote is a floor on what
        # the card had; the votes before the restart are not on the row.
        self.pay_votes = {}
        self.pay_labelled = set()
        if self.pay is not None:
            cents = _cents(self.pay)
            self.pay_votes[cents] = 1
            if row.get('payLabelled'):
                self.pay_labelled.add(cents)
        # A correction is on every row of the card after it, so the newest
        # says it; left None, the first row after a restart dropped it.
        self.corrected = (dict(row['corrected'])
                          if isinstance(row.get('corrected'), dict) else None)
        # Still deliberately not restored: screen_wanted and promo_said (see
        # note_screen — a stamp nothing in this process wrote), recent (a
        # restart forgets it) and `written`, which counts this process's rows.
        # The episode is left as None so the next reading of this same card is
        # matched on content, not on a counter that restarted at zero with the
        # process.
        self.episode = None
        return row

    def consider(self, parsed, rate, now=None, ms=None, locked=None,
                 settled=False, whole=True, where=None):
        """Offer one confident reading. Returns the row written, or None.

        The caller decides confidence; this decides novelty.

        `where` is a fix from gps.Phone, or None. Passed straight through to the
        row rather than remembered on the log: the position belongs to the
        moment a row was written, and an offer read over ninety seconds while
        the car moves has no single place it happened. A row that was written
        without a fix stays without one.
        """
        at = now_ms(now)
        episode = parsed.get('episode')

        # A different payout is a different offer, whatever the episode counter
        # says. The counter lives in one accumulator in one process, so it is
        # only ever as trustworthy as the thing feeding it — and treating a new
        # payout as a correction to the last one would file two offers as one,
        # keeping only the second. Cheap to rule out, and it makes this correct
        # against any caller rather than only the one in the scan loop.
        #
        # Except that a reading which cannot be true is not evidence of
        # anything, least of all that the card changed. One real recording has
        # $10.30 read as $1030 with the decimal point lost, and that one
        # misreading did the damage twice over: it declared itself a new offer,
        # and then it became the payout the *next* reading was compared
        # against, so the correct $10.30 that followed looked like a third card.
        # Four rows, one card, and a $1,985/hr entry in the middle of them.
        impossible = OP.doubt(parsed.get('pay'), parsed.get('minutes'),
                              parsed.get('miles')) is not None
        # ...unless it is the same card read again, which is on_record's call:
        # a later reading that holds the card's labelled headline replaces the
        # first reading's payout under the same id (`corrects`), and one that
        # disagrees with it and is no better evidence writes nothing at all
        # (`stray`) rather than opening a second offer for one card.
        verdict = self.on_record(parsed, at)
        why = 'a later read of the card held its labelled headline'
        # One journey read at a second payout no label vouches for, with
        # nothing seen between the two readings that says the card left the
        # screen: a misread of the card on record, not a second offer. The
        # owner's journal (twin_ids.py, Dec 2026) had 280 cards filed under
        # two ids, 233 of them differing first in the payout and the second
        # id's first row a median 7 s after the first's — a glared pair that
        # agreed with itself on the wrong digits, and a new id for it,
        # because "a different payout is a different offer". That rule stays
        # wherever the card was seen to go (card_left): Uber does re-offer a
        # trip a few cents different, and the $25.09/$25.08 of 12 Oct had
        # another card between its visits. Here the existing votes decide
        # which payout the one id carries: a payout read over the label is
        # never outvoted by one that was not, and between two unlabelled ones
        # the one more readings held (corrects, with `corrected` saying so)
        # or the one on record (stray: counted, written nowhere). Only for a
        # caller that reports the gaps (sees_gaps); see __init__.
        if verdict == 'disputed' and self.sees_gaps:
            verdict = self._outvotes(parsed)
            why = ('more reads of the card held this payout than the one on '
                   'record, neither over its label')
        if verdict == 'stray':
            self._vote(parsed)
            self.last_at = at
            return None
        if verdict == 'corrects':
            self.corrected = {'from': self.pay, 'to': parsed.get('pay'),
                              'why': why}
            self.episode = episode
            self.pay = None
        elif verdict in ('new', 'disputed') and self.pay is not None \
                and parsed.get('pay') != self.pay:
            # A different payout and not this card: a different offer. Not
            # for a same-payout reading the accumulator called a replacement
            # ('new' too): every reading of that episode carries the flag, and
            # the episode test below is what answers it, once.
            self.episode = None

        if episode != self.episode:
            # A different card — or the same one after the accumulator's window
            # rolled over, or after a restart. Those two look identical from
            # here and must not become two offers, so a reading of the same card
            # arriving soon enough keeps the id it already had.
            #
            # "The same card" used to mean an identical reading, which is a test
            # OCR defeats by its nature: one real card read four times in
            # seventy seconds gave $10.30/31min/15.1mi, then $1030 with a lost
            # decimal point, then a bad merge at 40min/23.6mi, then the right
            # answer again — four rows, four offers, one card, and a $1,985/hr
            # entry among them.
            #
            # The payout is what identifies an offer. It is the figure the app
            # itself leads with, the one this reader gets right most often, and
            # the one a driver would use to say "that is the same offer". Two
            # genuinely different offers paying the same to the cent inside the
            # window is possible and rare; four rows for one card was neither.
            # Nothing is lost either way — every reading is still written, and
            # the reader picks between them by agreement rather than by
            # arrival order.
            #
            # A reading that cannot be true matches whatever is already there,
            # and an anchor that is still empty matches anything: neither one
            # can say the card changed, and both are better attached to the
            # offer in front of them than filed as an offer of their own.
            #
            # Unless the accumulator says otherwise. Matching on the payout is
            # a guess, and it is wrong exactly when a replacement card pays the
            # same to the cent — at which point this files two offers as one and
            # the second is never written at all, which is the failure this
            # whole file exists to prevent, arriving from the other direction.
            # The accumulator is the only thing in the rig that looks at the
            # legs, so it is the only thing that can tell a replacement card
            # from a re-read; it says so in `newCard` and this believes it —
            # about the card it was comparing against. A reading identical in
            # every figure to a card on the recent list is that card back,
            # which is _returning's question and not this one.
            seen_at = self.last_at if self.last_at is not None else self.first_at
            same_card_again = (self.content is not None and verdict == 'same'
                               and not parsed.get('newCard')
                               and seen_at is not None
                               and at - seen_at <= RESUME_WINDOW_MS)
            self.episode = episode
            if not same_card_again:
                # Leaving this card, so it goes on the list before anything
                # is looked up — the card just left is a card that can return.
                # On 12 Oct one did: a $4.95 card filed under a second id 13.6
                # seconds after its first, nothing between, every figure the
                # same.
                self._remember()
                back = None if impossible else self._returning(parsed, at)
                if back is not None:
                    # Its id, and its seq carried on rather than restarted:
                    # the sync keys an offer row on the pair, so a second seq 1
                    # under one id is a row the copy at home throws away.
                    self.id = back['id']
                    self.seq = back['seq']
                    self.first_at = back['firstAt']
                    self.places = list(back['places'])
                else:
                    self.id = '%d-%s' % (at, _cents(parsed.get('pay')))
                    self.seq = 0
                    self.first_at = at
                    # A different card is a different place. Reset with the
                    # rest of the identity, or the next offer inherits this
                    # one's address.
                    self.places = []
                # Emptied on a returning card too, so its first reading back is
                # written: that row is the record that the card was on screen
                # again, and a row landing is what points the screen slate back
                # at it after another card had it (see _owe_screen).
                self.content = None
                self.pay = None
                self.figures = None
                self.pay_votes = {}
                self.pay_labelled = set()
                self.corrected = None

        self.last_at = at
        # Read as the card on record (or as a new one): the window and the
        # gap count start again from here. A stray returned above, so it
        # renews neither.
        self.record_at = at
        self.record_breaks = self.breaks
        # Before anything decides whether to write. A reading that finally saw
        # the map is not a different reading — `content_of` does not look at
        # the address — so this is the only chance to keep it.
        if self.keep_places:
            for place in parsed.get('places') or []:
                if len(self.places) < OP.MAX_PLACES:
                    # Merged rather than appended, so one address read twice
                    # slightly differently is one address. See OP.same_place.
                    OP.merge_place(self.places, place)
        # Computed here rather than at the top, because it now asks about the
        # addresses and those are only settled once the identity above has had
        # its say — a new card clears them, and a reading of the same card adds
        # to them.
        content = content_of(parsed, self.places)
        if not impossible and parsed.get('pay') is not None:
            self.pay = parsed.get('pay')
            self.figures = (parsed.get('minutes'), parsed.get('miles'))
            cents = _cents(self.pay)
            self.pay_votes[cents] = self.pay_votes.get(cents, 0) + 1
            if parsed.get('payLabelled'):
                self.pay_labelled.add(cents)
        if content == self.content:
            # Nothing new about the reading — but possibly something new about
            # how much to believe it.
            #
            # `settled` means "this reading had stopped moving", and a row is
            # only ever written on the read where the reading *changed*, so at
            # that moment it is false by construction. 208 of 245 rows in one
            # real journal said the reading was still changing, including cards
            # read identically four times running, and the offers page printed
            # that warning on 85% of everything in it. A flag that fires on
            # nearly every row is not a flag, it is a description of the
            # mechanism that wrote it.
            #
            # So the moment the same reading comes back a second time, the row
            # is superseded once with the flag it has now earned. Once: the
            # third and fourth identical reads have nothing further to add, and
            # a journal that grows a row per look is a worse problem than the
            # one being fixed.
            if settled and not self.settled_written:
                self.settled_written = True
                self.seq += 1
                upgrade = row_for(parsed, rate, at, first_at=self.first_at,
                                  offer_id=self.id, seq=self.seq, ms=ms,
                                  locked=locked, settled=True, whole=whole,
                                  keep_places=self.keep_places,
                                  places=list(self.places), where=where)
                if self.corrected:
                    upgrade['corrected'] = dict(self.corrected)
                if self.journal.append(upgrade):
                    self.written += 1
                    self.screen_wanted = self._owe_screen(at)
                    self.landed_id = self.id
                    return upgrade
                # Not on disk, so not written: the next settled read tries
                # again. See the same three lines below.
                self.settled_written = False
                self.seq -= 1
            return None

        # Put back if the append fails. They moved before it, so a row that
        # never reached the file still counted as said: the next identical read
        # matched `content` and wrote nothing, and a card whose one append hit a
        # full or read-only card for a moment was never recorded once the card
        # came back, read after read of it on screen. The seq goes back with
        # them, so the retry carries the number the lost row had and the card's
        # rows stay 1, 2, 3 (the sync keys a row on (id, seq), and the failed
        # row was never sent: it is not in the file to send). The one case
        # where a failed append left its line in the file is a write that
        # landed and an fsync that then raised; the retry is then a second row
        # under the same pair, of the same reading, and the far end keeps
        # whichever it was sent first.
        was = (self.content, self.seq, self.settled_written)
        self.content = content
        self.settled_written = False
        self.seq += 1
        row = row_for(parsed, rate, at, first_at=self.first_at,
                      offer_id=self.id, seq=self.seq, ms=ms, locked=locked,
                      settled=settled, whole=whole,
                      keep_places=self.keep_places, places=list(self.places),
                      where=where)
        if self.corrected:
            row['corrected'] = dict(self.corrected)
        if self.journal.append(row):
            self.written += 1
            self.screen_wanted = self._owe_screen(at)
            self.landed_id = self.id
            return row
        self.content, self.seq, self.settled_written = was
        return None

    def on_record(self, parsed, at=None):
        """What this reading is to the card on record, in one word. The one
        place the question "is this the card on record?" is answered: consider()
        acts on it, and scan_pi asks it for the health tally's seen and kept
        (keep) and for the panel's CHECK THE PAY (pay_disagrees), which each
        used to restate it — four copies that had already drifted apart (the
        Dec 2026 review, identity-rule-copies). Asks; changes nothing.

          'same'      the card on record: a reading that cannot be true (it is
                      evidence of nothing, so it matches what is there), an
                      anchor still empty, or the same payout to the cent.
          'corrects'  the card on record read again with another payout, held
                      over the card's label, that replaces the one on record
                      under the same id.
          'stray'     the same, outvoted so far: counted, written nowhere.
          'disputed'  the card on record read again with another payout that
                      no label vouches for. What becomes of it is consider()'s
                      call (see there); the panel says CHECK THE PAY over it.
          'new'       anything else: another card, or a card come back.

        THE SAME CARD is asked strictly, because the cost of a wrong yes is
        two offers filed as one, and the payout-is-identity rule above exists
        to prevent exactly that: a card that has landed (`landed_id`), read
        last inside CORRECT_WINDOW_MS, with the same minutes (never a deadline
        card, whose deadline moves with the clock), and the same places — every
        one of the shorter list among the other's (_places_agree); where
        neither names a place, the same miles (same_card). And not
        a card the accumulator called a replacement (`newCard`). The miles are
        not asked where places are: on 17 Nov OCR read the card's "(1.5 mi)"
        as "15 mi" on later reads of the same card. Uber offering a trip again
        a few cents different (the $25.09 and $25.08 of 12 Oct, _returning)
        is still two offers: another card came between them.

        THEN THE EVIDENCE. Only a reading whose payout is the figure over
        the card's label (`payLabelled`) can correct one: at once where the
        payout on record never was, and otherwise once more readings of the
        card have held it than held the one on record. Until then it is a
        stray — counted, not written, so the readings that agree with it can
        overtake the record and one stray read cannot undo a correction.
        """
        at = now_ms() if at is None else at
        pay = parsed.get('pay')
        if OP.doubt(pay, parsed.get('minutes'), parsed.get('miles')) is not None:
            return 'same'
        if self.pay is None:
            return 'same'
        if pay == self.pay:
            # ...unless the accumulator called it a replacement paying the
            # same to the cent, which consider() believes (its episode test).
            # scan_pi's tally counted such a reading as the card on disk, so
            # a same-pay replacement that never locked was missing from saw
            # minus kept (the Dec 2026 review, identity-rule-copies).
            return 'new' if parsed.get('newCard') else 'same'
        if pay is None or not self.same_card(parsed, at):
            return 'new'
        # Not a labelled figure: corrects nothing at once. Two readings of one
        # journey a cent apart with no label on either are Uber offering the
        # trip again as often as a misread (test_repeats, "a re-offer a cent
        # different"), and nothing on the card says which; the panel says
        # CHECK THE PAY over it (scan_pi.pay_disagrees), and consider()
        # decides by whether the card was seen to leave between the two.
        # A reading identical to a card just left is that card back, as
        # below: _returning's, not a dispute about this one.
        if not parsed.get('payLabelled'):
            back = self._recent_match(parsed, at)
            if back is not None and back['id'] != self.id:
                return 'new'
            return 'disputed'
        cents, held = _cents(pay), _cents(self.pay)
        # One more than the payout on record, not as many: a tie that went to
        # the newer figure would swing back and forth on a card whose reads
        # alternate between the two, a row each way.
        if held not in self.pay_labelled:
            # Unless the labelled figure is a card just left, come back whole.
            # A lone unlabelled misread that locks ($12.99 read "$12.89 Gu
            # ranteed" off one glared pair) is an offer of its own beside the
            # right one, as the 17 Nov entry's Open note says; the clean
            # $12.99 four seconds later is then the same card to same_card and
            # nothing labelled is on record, so this used to rewrite the
            # misread's id to $12.99 — and the first card, still on `recent`,
            # never got its id back. Two ids ending at one payout, one route,
            # seconds apart: twin_ids.py's profile. A reading identical to a
            # recent card in every figure is that card back, which _returning
            # answers once this says None; the misread keeps its one row.
            # Only here, where the record has no label of its own: a labelled
            # record outvoted is a correction of a card that was read right
            # at least once, and that is the vote's call below.
            back = self._recent_match(parsed, at)
            if back is not None and back['id'] != self.id:
                return 'new'
            return 'corrects'
        if self.pay_votes.get(cents, 0) + 1 > self.pay_votes.get(held, 0):
            return 'corrects'
        # A labelled figure outvoted so far: counted (consider, _vote), not
        # written, so the readings that agree with it can overtake the one on
        # record.
        return 'stray'

    def _vote(self, parsed):
        """Count a stray: the reading's payout one more vote, and labelled if
        it was read over the card's label. Apart from on_record, which only
        asks, so scan_pi can ask it as often as it likes."""
        cents = _cents(parsed.get('pay'))
        self.pay_votes[cents] = self.pay_votes.get(cents, 0) + 1
        if parsed.get('payLabelled'):
            self.pay_labelled.add(cents)

    def _outvotes(self, parsed):
        """A disputed reading (unlabelled, the card on record, no gap seen)
        against the votes: 'corrects' once more readings of the card have
        held its payout than held the one on record, 'stray' until then — and
        always 'stray' against a payout on record that was read over its
        label, which one read without the label never outvotes. One more, not
        as many, for the reason on_record gives."""
        cents, held = _cents(parsed.get('pay')), _cents(self.pay)
        if held in self.pay_labelled:
            return 'stray'
        if self.pay_votes.get(cents, 0) + 1 > self.pay_votes.get(held, 0):
            return 'corrects'
        return 'stray'

    def keeps(self, verdict):
        """Whether consider() files a reading on_record called `verdict` under
        the card on record — so a reading of it is not a card the rig saw and
        never kept (scan_pi's health tally)."""
        return verdict in ('same', 'corrects', 'stray') or \
            (verdict == 'disputed' and self.sees_gaps)

    def card_left(self):
        """The scan loop saw the card leave: a read with no card in it, or a
        read of another card. Whatever is read next is not the card on record
        read on without a break, so another payout on its journey is a second
        offer (consider) and a labelled one corrects nothing (same_card).
        Counts; writes nothing. Any doubt about whether a read saw the card
        belongs here, because a gap too many costs a card under two ids, as
        before, and a gap missed could file two offers as one."""
        self.breaks += 1

    def pay_in_doubt(self):
        """Whether the card on record has been read at another payout too, and
        no reading held the one on record over the card's label: two payouts
        read for one id and nothing on the card to say which. scan_pi keeps
        CHECK THE PAY on the panel over every read of such a card, not only
        over the disputed ones, since the one id now carries both. Only a
        disputed reading filed under the card (sees_gaps) can leave a vote
        for an unlabelled payout beside an unlabelled record."""
        if self.pay is None:
            return False
        held = _cents(self.pay)
        if held in self.pay_labelled:
            return False
        return any(c != held and n > 0 for c, n in self.pay_votes.items())

    def same_card(self, parsed, at=None):
        """Whether this reading is the card on screen — landed, read last
        inside CORRECT_WINDOW_MS, the same minutes and the same places — read
        again, whatever payout it holds. See on_record, which this is the
        first half of; scan_pi asks it too, so a reading it corrects is not
        counted as a card seen and never recorded."""
        at = now_ms() if at is None else at
        if self.id is None or self.landed_id != self.id or self.record_at is None:
            return False
        # From the last reading OF the card on record (`record_at`), not the
        # last reading at all: a stray renewed the window, so a card read at
        # an outvoted payout read after read held it open for as long as it
        # stayed up (the Dec 2026 review, labelled-reoffer-merged).
        if parsed.get('newCard') or not 0 <= at - self.record_at <= CORRECT_WINDOW_MS:
            return False
        # ...and not across a read that saw the card go (card_left): a
        # journey read again after the screen showed something else is a
        # card offered again, whatever it pays, and a labelled payout on it
        # is that offer's and corrects nothing.
        if self.breaks != self.record_breaks:
            return False
        minutes, miles = self.figures if self.figures else (None, None)
        # The minutes on both, and equal. A deadline card states none and its
        # deadline moves with the clock, so it is never corrected this way.
        if minutes is None or parsed.get('minutes') != minutes:
            return False
        read = parsed.get('places') or []
        if read and self.places:
            return _places_agree(read, self.places)
        # Neither names a place: the miles must agree instead.
        return not read and not self.places and miles is not None \
            and parsed.get('miles') == miles

    def _remember(self):
        """Put the card on screen on the recent list. A card with no believable
        reading has no figures to be recognised by, and is not remembered.

        Never two entries for one id: a card comes off the list when
        _returning hands it back, so the entry here is the only one, with the
        seq it has now."""
        if self.figures is None:
            return
        self.recent.append({'id': self.id, 'seq': self.seq,
                            'firstAt': self.first_at, 'at': self.last_at,
                            'pay': self.pay, 'figures': self.figures,
                            'places': list(self.places)})
        del self.recent[:-RECENT_CARDS]

    def _returning(self, parsed, at):
        """The recent card this reading is, come back, or None — and off the
        list if found, since it is the card on screen again.

        Identical, not similar: the same payout to the cent, the same minutes
        and the same miles as that card's last believable reading, and the same
        places wherever both name any. Nothing looser is safe here, because
        everything looser is a rule this file has already refused. The payout
        alone is the guess consider() calls rare-but-real for two different
        cards, and a payout a few cents apart is not a misreading: Uber
        re-offers a trip a few cents different. On 12 Oct a $25.09 card had a
        $25.08 one between its two visits, the same trip offered at two prices.
        Two offers, and filed as two.

        That $25.09 card is also the one of the shift's 9 this leaves under two
        ids. Its address came back read differently enough that OP.same_place,
        the rule the union across frames already trusts, scores the two
        readings 0.875 against its 0.90 line. A merge missed costs a row
        counted twice, which is where every one of the 9 was before; a merge
        made wrongly would file one card's readings under another's verdict.

        A reading with no distance is never matched: a payout and nothing else
        is the guess again. A card whose minutes the card itself never stated
        (the deadline card) compares as stated — no minutes on either side —
        because its deadline moves with the clock: the $10.18 card read 7:12
        then 7:13 PM thirty-five seconds apart.

        Inside RESUME_WINDOW_MS of when that card was last seen, both ways, for
        the reason resume() gives: a Pi's clock steps, and a card from the
        far side of a step is not the card on screen.
        """
        card = self._recent_match(parsed, at)
        if card is not None:
            self.recent.remove(card)
        return card

    def _recent_match(self, parsed, at):
        """The recent card this reading is identical to, left on the list —
        _returning's test, asked without taking the card off it, so on_record
        can ask it too (see there)."""
        miles = parsed.get('miles')
        if miles is None:
            return None
        figures = (parsed.get('minutes'), miles)
        cents = _cents(parsed.get('pay'))
        for card in reversed(self.recent):
            age = at - card['at']
            if age > RESUME_WINDOW_MS or age < -RESUME_WINDOW_MS:
                continue
            if _cents(card['pay']) != cents or card['figures'] != figures:
                continue
            if not _places_agree(parsed.get('places') or [], card['places']):
                continue
            return card
        return None

    def _owe_screen(self, at):
        """What to put on the screen slate now that a row has reached the file.

        Called from both append paths, BEFORE `landed_id` moves, because
        `landed_id` is still the last card that landed and that is the whole
        test: a row of the SAME card is not a new card.

        This is what makes "one screen row per card" true rather than
        approximately true. Both paths used to arm it outright, and a card does
        not write one row — it writes one per reading that improves on the last,
        plus a settled upgrade. So a card that landed four rows re-opened the
        question three times after its screen had already been answered, and
        the bound this feature rests on was really "one per landed ROW". On a
        navigation screen sitting in front of the camera for a whole delivery
        that is the difference between one row and a handful, in a file that is
        only ever appended to.

        A card already part-way through being answered stays where it is:
        returning the current value leaves the third element alone.
        """
        if self.landed_id == self.id:
            return self.screen_wanted
        return (self.id, at, None)

    def saw_card(self, pay):
        """A payout was read off a frame. Drop the screen slate if it is not
        the armed card's. Returns True if it was dropped.

        The slate is armed by a card REACHING THE FILE, and a card that is seen
        and never recorded arms nothing — which is not a rare case but a
        measured one: `saw` minus `kept` is the figure the offers page turns
        into "3 times the scanner picked a payout off the screen and never
        managed to record it". `consider()` is only called on a reading that is
        ready and locked, so a card that never locks never lands, never arms,
        and never clears.

        Without this the slate is "the last card that LANDED" while the driver
        is looking at a different one. Reproduced end to end: card A lands,
        card B is read once and never locks, the driver accepts B, and the
        navigation screen after it is written `after: <A>` — a pairing that
        names an offer the driver did not take, indistinguishable from a real
        one, in the file that cannot be rewritten. `note_screen`'s own docstring
        refuses the analogous `resume()` case on exactly this principle.

        The payout is what says "a different card", for the same reason it is
        what `consider` identifies an offer by: it is the figure the app leads
        with and the one this reader gets right most often. A reading that
        cannot be true says nothing about anything and is ignored here as it is
        there — both ask `OP.doubt`, which is where that rule lives.

        Dropping rather than re-arming, and the asymmetry is the point. A card
        seen and not recorded has no stamp this process wrote, so there is
        nothing honest to pair a screen with; the cost is a missing row and the
        alternative is a wrong one.
        """
        if self.screen_wanted is None or pay is None:
            return False
        if self.pay is not None and pay == self.pay:
            return False
        if OP.doubt(pay, None, None) is not None:
            return False
        self.screen_wanted = None
        return True

    def note_screen(self, text, places=None, card_was_up=False, now=None):
        """What the phone showed after a card landed. Returns the row, or None.

        Records only. Nothing here writes `accepted`, and nothing reads these
        rows yet — a recogniser built on two screenshots would be a guess about
        the one field every earnings figure on every screen is gated on, and a
        wrong tick is a taken job that never happened in the one file that
        cannot be rewritten. So this collects the evidence and stops, and what
        it collects gets measured against ticks the driver made by hand before
        anything is built on it.

        The caller decides the screen had no payout on it; this decides whether
        it followed a card, and writes it once.

        The raw reading, not the flattened one, for the same reason `row_for`
        keeps `rawText`: flattening throws away which LINE each thing sat on,
        and on these screens the line IS the grammar — "Deliver to Daria I." is
        a line, and the same words scattered through a flattened blob are not
        evidence of anything.

        `places` is what the reader made of the frame, and it is RECORDED rather
        than acted on. The caller's payout test is the app's own grammar for
        "this is a card" and it is the only one that holds: a merchant name is
        NOT, because an Uber navigation screen names the destination the same
        way a card names the shop — the screenshot this was built from reads
        `BCG Solvane / 1075 Plumleigh St NE Ste 3800, Solvane, GA`. Refusing a
        frame for naming a place would throw away exactly the screens worth
        collecting, and trusting one would be the recogniser this must not
        invent. So the frame is written and what it named is written with it,
        and whoever builds the detector can partition on it with the evidence in
        front of them.
        """
        text = text if isinstance(text, str) else ''
        if not text.strip():
            return None
        # Nothing is owed a screen: either no card this process wrote has
        # reached the file, or the one that did has already been answered.
        #
        # Those two are one question and one field on purpose. A navigation
        # screen sits in front of this camera for a whole delivery and is read
        # every time anything else moves, so "once per card, not once per look"
        # is what keeps one job from appending a few hundred rows of the same
        # screen to a file that is only ever appended to — and a card that never
        # landed has nothing for a screen to have followed, which saying
        # otherwise would invent.
        #
        # `resume()` deliberately leaves this alone, so a scanner that came back
        # mid-card writes nothing about the screen after it until the next card
        # lands. That is a real gap and it is the right one: resume adopts an id
        # off the disk without knowing when this process last agreed with it,
        # and a pairing measured against a stamp nothing here wrote is exactly
        # the evidence this collection must not manufacture.
        if self.screen_wanted is None:
            return None
        after, landed_at, wrote = self.screen_wanted
        # `wrote` is what has already been written against this card: None for
        # nothing, or the `card_was_up` of the row that was. A card is answered
        # ONCE, with one exception — a frame taken while a card was still on
        # screen at the previous read may be replaced, once, by one taken when
        # there was not.
        #
        # That exception is the whole reason this is not a boolean. An offer
        # card that loses its payout to glare for a single frame reads
        # `pay: None` over a card, and a corpus whose row for that card is the
        # card's own text has the positive class filed in the negative slot —
        # the one confusion a recogniser built on these rows could not survive.
        # Refusing such a frame outright was the first answer and it was worse:
        # on a rig whose reads are driven by a motion gate, the frame right
        # after an accept is sometimes the ONLY one, and refusing it loses the
        # screen rather than mislabelling it. So it is written, it is labelled,
        # and the first clean frame inside the window supersedes it.
        #
        # Two rows at most, sharing an id and separated by `seq`, which is the
        # same convention every superseded reading in this file already uses.
        if wrote is False:
            return None
        if wrote is True and card_was_up:
            return None
        at = now_ms(now)
        # Both ends of the window, and the negative end is not symmetry for its
        # own sake.
        #
        # The forward jump this rig is famous for is already covered by the far
        # edge: a Pi boots in 1970 and steps to real time when the network
        # arrives, and a card stamped before that step with a screen read after
        # it comes out DECADES apart — a huge positive age, refused for being
        # outside the window. It is the other direction that needs its own arm.
        # NTP corrects a fast clock by stepping it BACKWARDS, and `time.time()`
        # goes with it, so a screen genuinely read after a card can be stamped
        # before it. A negative age is not a fresh screen and it is not an old
        # one; it is a clock that moved, and saying nothing is the honest answer
        # rather than filing a pairing whose `afterMs` would have to be a lie.
        age = at - landed_at
        if age < 0 or age > SCREEN_WINDOW_MS:
            return None
        row = {
            'v': SCHEMA,
            'kind': 'screen',
            'at': at,
            # Stamped from the clock the way the dropoff sighting rows are, and
            # carrying the same caveat: two in one millisecond would be one key
            # to the sync and one of them dropped. One per card makes that
            # unreachable here.
            # Keyed on the CARD, not on the clock, so that the two rows a
            # card may produce are one row superseded rather than two rows
            # about the same moment. `seq` is what tells them apart, exactly as
            # it does for the readings of an offer, and the sync keys on the
            # pair.
            'id': 'screen-%s' % after,
            'seq': 1 if wrote is None else 2,
            # Which card this followed. The whole value of the row: an offer
            # and the screen that came after it is the pair a recogniser has to
            # be measured on, and either half alone says nothing.
            'after': after,
            # How long after, because "the screen five seconds later" and "the
            # screen two minutes later" are different evidence and a reader
            # months from now can only tell them apart if it is written down.
            'afterMs': int(age),
            'text': text[:TEXT_KEPT],
            # What the reader made of the frame, so the one thing that could
            # make this row a degraded CARD rather than a screen is on the row
            # itself instead of being guessed at afterwards. Capped and
            # normalised the way row_for's own places list is; absent rather
            # than empty, so a frame that named nothing looks different from a
            # build that did not record it.
            'places': [p[:OP.MAX_PLACE] for p in (places or [])
                       if isinstance(p, str) and p][:OP.MAX_PLACES] or None,
            # Whether the rig still believed a card was in front of it at the
            # previous read. The one thing that separates a navigation screen
            # from one glared frame of the card before it, written down rather
            # than decided on — see the supersede rule above.
            'cardWasUp': bool(card_was_up),
        }
        if not self.journal.append(row):
            return None
        self.screen_wanted = (after, landed_at, bool(card_was_up))
        return row

    def note_promo(self, text, now=None):
        """The app's zone prompt was in front of the camera. Returns the row,
        or None.

        A record, and never an offer. The prompt — "Switch to this zone
        with peak pay! +$1.00/order ... Don't switch" — has no payout once
        find_pay refuses its bonus (see OP.PAY_IS_PER_ORDER), so the loop writes
        no offer for it. Five of them were offers on the owner's week; this is
        where they go instead, so the driver's record still says the app asked
        and when, rather than the prompt disappearing with nothing saying so.

        And it ENDS the window of the card before it, which is the one thing
        here that is not just a record. note_screen files the next payout-free
        frame against the last card that landed, for the accept detector to be
        measured on; saw_card drops that slate when a different payout is read,
        because whatever the phone shows after a second card is not the first
        card's screen. The prompt is the same case without a payout. Before the
        bonus was refused it WAS a payout, $1, and saw_card dropped the slate on
        it; refused, it would have left the slate armed, and a navigation
        screen read inside three minutes of the card would have been written
        `after: <that card>`, with the app's own prompt read in between. On
        the week that card was never the one taken: all five cards read just
        before the five prompts went unticked, 10.6 to 818.5 seconds before
        them, and three were inside SCREEN_WINDOW_MS. So the slate goes, as for any other
        screen that is not the card's: a missing row rather than a wrong one.
        It goes on every read of a prompt, written or not — a prompt that the
        window keeps out of the file is still on the phone.

        The prompt is not itself filed as the card's screen. It is written
        here, once, with `at`, so a card and the prompt after it can be paired
        by time by whoever builds the detector; writing it under both kinds
        would be the one prompt in two places, and whether it landed in one or
        the other would depend on whether a card had happened to land first.

        Not written again while the last prompt written offered the same bonus,
        ending at the same time, and is less than PROMO_WINDOW_MS old. The LAST
        one, not every one: the app shows one prompt at a time, so a prompt
        that comes back after another is asked again. Keyed on the bonus as the
        parser reads it — `$1.00/order` — and when it runs out (PROMO_ENDS),
        and not on the whole frame. Row 71's one prompt was kept as six
        different texts, its zone line reading "9A", ">A", "SA" and "3A" over a
        map that read differently every time, so a key on the frame would have
        written it six times at the least; the bonus and its end read the same
        on every kept frame of all five prompts.
        """
        text = text if isinstance(text, str) else ''
        flat = OP.normalize(text)
        bonus = OP.PAY_IS_PER_ORDER.search(flat)
        # Not a prompt, whatever the caller thought. One rule for what the
        # prompt is, and it is the parser's.
        if bonus is None:
            return None
        # Before the window and before the append: the prompt on the phone is
        # what ends the card's window, not whether this row of it was written.
        self.screen_wanted = None
        ends = PROMO_ENDS.match(flat, bonus.end())
        key = ''.join((flat[bonus.start():ends.end()] if ends
                       else bonus.group(0)).split()).lower()
        at = now_ms(now)
        if (self.promo_said is not None and self.promo_said[0] == key
                and at - self.promo_said[1] < PROMO_WINDOW_MS):
            return None
        row = {
            'v': SCHEMA,
            'kind': 'promo',
            # Stamped from the clock and keyed on it, with the seq the sync
            # needs beside it: server.js's syncKey drops a kind row without
            # both. Two in one millisecond cannot happen here — one call per
            # read, on the loop's own thread.
            'id': 'promo-%d' % at,
            'seq': 1,
            'at': at,
            # As read, line breaks and all, and capped like every other text
            # this file keeps.
            'text': text[:TEXT_KEPT],
        }
        if not self.journal.append(row):
            return None
        self.promo_said = (key, at)
        return row


# How much of a reading to keep on the row. A ride card reads to about 80
# characters and a delivery card to fewer; the headroom is for the frames where
# the crop takes in a slice of the map behind the card, which are exactly the
# frames worth studying later.
#
# 220 was that estimate and the estimate was low. The first export to carry this
# column came back with 99 of its 309 cards sitting exactly on the cap — a third
# of the corpus cut off mid-card, and cut off at the END, which is where the
# pickup, the dropoff and the second leg of a ride live. Re-parsing a truncated
# card gives a different answer from the one the rig gave, so the very rows most
# worth studying are the ones this column could not answer for.
#
# The headroom was for map spill and there is more of it than expected: the
# frames that overrun are the ones where the crop took in a slice of the screen
# behind the card, which is exactly the case the text is kept for. 600 clears
# every card in that export with room over. The cost is about 380 bytes on the
# offers that use it — under 80KB across a 200-offer shift, on a file that is
# already appended to once per reading.
TEXT_KEPT = 600


def content_of(parsed, places=None):
    """What makes this reading different from the last one of the same card.

    Not the payout: the accumulator already keys on that, and the whole point of
    a superseding row is that the payout held still while the journey got
    clearer. Distance and item count are in here because both move money —
    distance through running cost, items through the shopping allowance — with
    the minutes untouched. So is the deadline, which on a delivery card *is* the
    duration: a card whose deadline is re-read differently is a different
    reading, and without this it superseded nothing and the correction never
    reached the file.
    """
    return (parsed.get('pay'), parsed.get('minutes'), parsed.get('miles'),
            parsed.get('items'), bool(parsed.get('hasTotal')),
            bool(parsed.get('milesUncertain')), parsed.get('deliverBy'),
            tuple(parsed.get('places') or () if places is None else places))


def card_app(parsed):
    """Which app's card a reading is: 'uber', 'doordash' or None.

    The reader's own typing of the card's text (OP.screen_type), and nothing
    else: no guess off the pay, the shape of the figures or the app last seen.
    None is the answer whenever the screen type is 'unknown' — a lone "$7.09
    34 min total" is on both apps' cards, and the corpus's 17 such payouts
    are exactly the readings with no app's own words in them.

    ONE function for the row and the offer line (scan_pi.emit_offer), so the
    file and what server.js holds the order in the car by can never name two
    apps for one card. Off `text`, as the line always took it; the stored
    `text` is `rawText`, and the two give the same app on all 438 of the
    corpus's texts with a payout, so a reader working it out again from a
    row (server.js rowApp, tools/places_report.js appOf) gets this answer.
    """
    return OP.screen_type(parsed.get('text') or '')['app']


def figures(parsed, rate, whole=True, verdict_only=False):
    """The figures every record of one reading states, worked out once.

    Three things write a reading down — the row (row_for), the reading the
    panel is sent (scan_pi.emit) and the offer line server.js holds the order
    in the car by (scan_pi.emit_offer) — and each used to build these nine
    from `parsed` and `rate` by hand. Ten of the fifteen keys emit and
    emit_offer share were spelled differently, and one of the spellings was a
    fault: emit_offer took `miles` from rate() and the two `miles*` flags from
    parse(). On a deadline card rate() is where a lost decimal is put back
    ("$18.00 Guaranteed (incl. tip) 24 mi Deliver by 6:25 PM" is 2.4 mi,
    corrected), so the offer line said 2.4 miles and "not corrected" in one
    breath, and Map view's yardstick (MapView.cardYardstick) trusted a
    distance the reader had repaired. The row and the panel took both from
    rate() and said corrected.

    Each figure from the verdict, falling back to the card only where rate()
    gave no answer of its own, for the reasons row_for gives against each.

    `verdict_only` is the one deliberate difference between the builders that
    lives here: the panel and the offer line never state a rate, a cost or a
    billed time beside no verdict, and the row stores whatever rate it was
    handed — a hand-built one from the keypad or a re-rate carries numbers and
    no `ready`. rate() itself returns none of the three without a verdict, so
    on everything the loop hands over the two answers are the same.
    """
    miles = rate.get('miles')
    if miles is None:
        miles = parsed.get('miles')
    got = {
        'pay': parsed.get('pay'),
        'miles': miles,
        # `in rate` rather than a truthiness test, because False is the answer
        # for most readings and is not a missing one.
        'milesCorrected': bool(rate['milesCorrected'] if 'milesCorrected' in rate
                               else parsed.get('milesCorrected')),
        'milesUncertain': bool(rate['milesUncertain'] if 'milesUncertain' in rate
                               else parsed.get('milesUncertain')),
        'perHour': _round(rate.get('perHour'), 2),
        'cost': _round(rate.get('cost'), 2),
        # `minutes`, the name rate() returns the billed time under: emit_offer
        # once asked for a `billedMinutes` key nothing produces and published
        # the card's minutes as the billed ones (see the Shop & Deliver case
        # in scan_pi.emit_offer).
        'billedMinutes': _round(rate.get('minutes'), 1),
        'state': rate.get('state'),
        'whole': bool(whole),
    }
    if verdict_only and not rate.get('ready'):
        got.update(perHour=None, cost=None, billedMinutes=None)
    return got


def row_for(parsed, rate, at, first_at=None, offer_id=None, seq=1, ms=None,
            locked=None, settled=False, whole=True, keep_places=True,
            places=None, where=None):
    """One offer, as it will be stored.

    Numbers only, and each one either read off the card or derived from the
    settings in force at the time. The settings are stored alongside rather than
    assumed, because they change: a row saying only "$10.61/hr, PASS" is
    unreadable a month after the target moved, with no way to tell a verdict
    that was right then from one that would be wrong now.
    """
    fig = figures(parsed, rate, whole)
    pay = fig['pay']
    # The distance the verdict was actually made over, for the same reason the
    # minutes below come from rate(): a delivery card states a distance with no
    # time beside it, so parse() had nothing to check it against and rate() —
    # which knows the clock — is where a lost decimal is recovered. Storing the
    # card's apparent 24 miles beside a rate worked out over 2.4 would be a row
    # that cannot be reconciled with itself. Falls back to the parsed value for
    # a row written before rate() returned one (figures()).
    miles = fig['miles']
    # The minutes the verdict was actually made over. On a delivery card that
    # is the time left until the deadline, which parse() cannot work out on its
    # own — so it comes back from rate(), and only falls back to the card's own
    # figure for a row written before that existed.
    minutes = rate.get('cardMinutes')
    if minutes is None:
        minutes = parsed.get('minutes')
    # Taken from the verdict rather than worked out again here, for the same
    # reason `miles` and `minutes` above are: two answers to one question drift,
    # and a row that disagrees with the screen the driver saw cannot be argued
    # with later — which is the whole use of keeping it.
    #
    # They had already drifted. OP.doubt() takes three numbers and can only ask
    # whether those three can be true; rate() also weighs the SHAPE of the
    # reading, and refuses a rate worked out over one leg of a journey the card
    # printed two of. So a card the panel refused at $220.80/hr was written down
    # with `state: 'doubt'` and `doubt: None` — a row saying it was not judged
    # and declining to say why, which is the one thing a record of a refusal is
    # for. The offers page then explained it as a crop that clipped the card,
    # which is a specific claim and a false one: the leg was in the crop and its
    # hour read as an "l".
    #
    # The fallback is for a hand-built rate dict — the keypad, a test, an older
    # row being re-rated — that has no verdict in it to take.
    why = rate.get('doubt') if 'doubt' in rate else OP.doubt(pay, minutes, miles)
    # `places` overrides the reading's own, so a caller that has been watching
    # the card for longer than one reading can hand over everything it saw. The
    # settled upgrade rebuilds the row from the current reading, and an address
    # the current reading happened to miss would otherwise be dropped from a row
    # that already had it. See OfferLog.places.
    places = (places if places is not None else parsed.get('places')) \
        if keep_places else []
    # The reading's own record of which END the card printed each of those
    # names against — used only when the list it describes is the list being
    # stored. See OP.place_ends for what it fixes.
    #
    # The condition is the whole point and it is not caution. `places` above
    # can be the CALLER'S list rather than the reading's: OfferLog watches a
    # card across readings, and after a restart it restores names out of
    # `content` while the reading starts again from none. An ends list read
    # against the wrong entries would put the layout's answer on somebody
    # else's name, which is worse than not having it — the fault being fixed,
    # with a fix's confidence behind it.
    #
    # Element for element, not by length. The two lists are built by the same
    # merge over the same readings, so on the owner's week they are identical
    # on 1,164 of 1,166 offers and the two that differ differ only in which
    # reading of one entry was kept — so the guard costs almost nothing and
    # cannot misfile anything.
    _ends = parsed.get('placeEnds') if places == parsed.get('places') else None
    return {
        # Rows outlive the code that wrote them. One integer buys a reader that
        # can tell a schema change from corruption.
        'v': SCHEMA,
        'id': offer_id,
        'seq': seq,
        'at': at,
        'firstAt': first_at if first_at is not None else at,
        # --- as read off the card -------------------------------------------
        'pay': pay,
        # Whether that payout is the figure the card prints over its label (OP's
        # `payLabelled`). On every row from the build that reads the label
        # stretch, so the server's fold (server.js withPay) knows this row's
        # payout was read under it and never parses its text again — on a lite
        # rig it then never loads the parser for the rows it writes.
        'payLabelled': bool(parsed.get('payLabelled')),
        # The part of the payout the card calls Boost+ or Peak Pay (OP boost_of),
        # kept so the Trends tab's boost share has something to count. Read for
        # the record only: no verdict or figure is worked from it.
        'boost': parsed.get('boost'),
        'minutes': minutes,
        'miles': miles,
        # How much of those two is the drive to the pickup rather than the job.
        #
        # `minutes` and `miles` above are the whole journey the card stated,
        # which is the right thing to judge an offer on and the wrong thing to
        # measure geography with: the approach moves with wherever the car
        # happened to be when the card arrived, so the same two places produce a
        # different total every time. Subtracting it is the only way a row says
        # anything about the distance between two JOBS — which is the question
        # a second order raises and the one the rig refuses to guess at.
        #
        # Null on most delivery cards, which state one "total" and never split
        # it. Null is the honest answer and not a zero: see OP.to_pickup, which
        # refuses three separate ways rather than estimating.
        #
        # Written from today forward and unrecoverable for the rows already on
        # disk. That is the whole reason it is here before anything is built on
        # it: the journal is append-only, and a shift that went by without this
        # is a shift nothing can go back for.
        'toPickupMinutes': _round(parsed.get('toPickupMinutes'), 1),
        'toPickupMiles': _round(parsed.get('toPickupMiles'), 1),
        'items': parsed.get('items'),
        # What the card called itself. None when it never said, which is not
        # the same as "a ride" and must not be folded into one — see the kinds
        # split on the offers page.
        'shop': True if parsed.get('shop') else None,
        # ...and whether it was Uber's add-on, an order to carry WITH the one
        # in the car (OP.is_addon). None when not, as `shop` is: the 16 Oct
        # rows had no such field, and a review could not tell the two add-on
        # cards that replaced an order from any other card.
        'addon': True if parsed.get('addon') else None,
        # ...and Uber's Exclusive tag (OP.exclusive_tag): True, 'early' or
        # None, a label tools/strategy.js counts acceptance requests with.
        # None is "not read", never "not exclusive".
        'exclusive': parsed.get('exclusive') if parsed.get('exclusive') in (True, 'early') else None,
        # ...and which app's card it was: 'uber', 'doordash', or None when the
        # read could not tell (card_app). The owner, Nov 2026: "no need to
        # display the tag but take note of it in the logged information from
        # the ocr scan". The offer line has said it since the two-orders work
        # and the row never did, so every per-app table server.js works out of
        # the journal (perMileSeen, cardVsReal, refigured) filed every offer
        # under "other", and tools/ worked it out again from the text.
        'app': card_app(parsed),
        # ...and Uber's ride product as the card printed it (OP.ride_product):
        # 'UberX', 'Comfort'..., or None. The owner, Nov 2026: "can the offers
        # page have an option to select uber rides specifically?" — until this
        # the page guessed a ride from the card's shape. None is "not printed
        # or not read", never "not a ride"; the rows written before this field
        # have no key at all, and server.js reads their kept text again with
        # the same parser (rowProduct) rather than anything here guessing.
        'product': parsed.get('product') or None,
        # --- what the scanner made of it ------------------------------------
        'perHour': fig['perHour'],
        'grossPerHour': _round(rate.get('grossPerHour'), 2),
        'perMile': _round(rate.get('perMile'), 2),
        'cost': fig['cost'],
        # What the arithmetic actually divided by, which stops matching the
        # card's own minutes the moment a pad or a shopping allowance is set.
        # Without it nothing can reconstruct the rate from the row.
        'billedMinutes': fig['billedMinutes'],
        'state': fig['state'],
        # --- the settings that produced that verdict -------------------------
        'target': rate.get('target'),
        'band': rate.get('band'),
        'costPerMile': rate.get('costPerMile'),
        # --- how much to trust the row ---------------------------------------
        'legs': parsed.get('legs'),
        'mergedFrom': parsed.get('mergedFrom'),
        'hasTotal': bool(parsed.get('hasTotal')),
        # From rate() as well, and for the same reason: on a delivery card the
        # correction happens there.
        'milesCorrected': fig['milesCorrected'],
        'milesUncertain': fig['milesUncertain'],
        'locked': bool(locked),
        # What the reader actually read, which is the one thing this file never
        # kept and the one thing every fix to the parser has needed.
        #
        # 568 real offers on record and not a single recoverable card: every
        # figure the reader derived is here and the text it derived them from is
        # not, so every question about the parser has had to be answered against
        # rendered replicas. Those replicas are honest about the shapes and say
        # nothing about what a camera does to a real screen at night — the
        # "Avg. wait time at pickup" line that switched the running cost off on a
        # third of one shift was found from three mangled fragments that happened
        # to survive in `places`, and only because the addresses were kept.
        #
        # Truncated, and truncated at the reading rather than the card: a real
        # ride card is about 80 characters and the cap is there for the frames
        # where the reader picks up half the map as well. It roughly doubles a
        # row, and WEEK_BYTES' 5.7MB a week was measured with it in — cheap
        # for the only evidence that can settle whether a parser change helps
        # on this driver's own phone.
        # Raw where the reader gave it raw. `text` is the flattened form every
        # parser rule works on, and the flattening throws away which LINE each
        # figure sat on — which is the part of a card's meaning that the last
        # two parser fixes had to rediscover from punctuation because it had
        # been discarded before anything could look at it.
        'text': ((parsed.get('rawText') or parsed.get('text') or '')[:TEXT_KEPT]
                 or None),
        # ...and what every OTHER frame of the same card read.
        #
        # A card is read four to eight times and the frames disagree — that
        # disagreement is the whole reason the accumulator exists. Only the
        # winner used to be written, with no account of what it beat, so the
        # one record of what this camera does to a real screen at night was
        # the one reading that happened to come out on top. See
        # accumulate.SCANS_PER_OFFER for the bound.
        'scans': [t[:TEXT_KEPT] for t in (parsed.get('scans') or [])] or None,
        # Whether the whole journey was in view: a line tagged as the total, or
        # both legs of a two-leg card. A reading without it is a *fragment*, and
        # a fragment always flatters the offer — the first leg of a two-leg card
        # on its own is a shorter, better-paying job than the card describes. So
        # it must never reach a median. It is written anyway, because an offer
        # that simply disappears is a hole nothing can account for later.
        'whole': fig['whole'],
        # --- where the car was when the card came up --------------------------
        #
        # Absent unless a GPS was reachable AND its fix was fresh, which is most
        # of the time: `gps.Phone.fix()` returns None for a position older than
        # twenty seconds, and the rig runs without a phone at all by default. A
        # row with no lat is a row that did not know, and that is a different
        # thing from a row at (0, 0).
        #
        # This is what makes the map exact instead of inferential. Handed
        # "Chipotle" a geocoder answers with a Chipotle, and handed a misread
        # street it answers with a real street somewhere — both with the same
        # confidence, neither necessarily in the state the driver was in. One
        # coordinate at the moment the card was read turns that from a guess
        # into a lookup bounded to where the car actually was.
        #
        # Five decimal places is about a metre, which is far finer than anything
        # here asks and still keeps the row small.
        #
        # `gpsAge` is kept because it is the difference between a position and a
        # claim. A fix a second old is where the car was; one nineteen seconds
        # old is a third of a mile of motorway ago, and a reader months later
        # can only tell those apart if the number is written down. `gpsErr`
        # and `gpsMode` for the same reason, and `gpsOk`/`gpsWhy` because they
        # are the one gate's answer — see fix_fields, which is also what the
        # offer line scan_pi.py prints is built from.
        #
        # And all seven go with `"keepPlaces": false`. This file's own header
        # promised that setting turned off "a record of where the driver was
        # and when", and until now it dropped the addresses and kept the
        # coordinates.
        **fix_fields(where, keep_places),
        # Whether the merged reading had stopped moving. Recorded rather than
        # required: a card whose OCR never settles is exactly the marginal
        # reading worth studying later, and refusing to write it would leave
        # the hardest offers missing from the data with nothing to say so.
        'settled': bool(settled),
        # A ride, or a receipt someone left on the screen, or a card the camera
        # simply got wrong? parse() has no offer-card token to check, so a fare
        # summary can satisfy it. Flagged, never dropped: a hole in the record
        # is worse than a row with a question against it.
        'suspect': not (_within(pay, SANE_PAY) and _within(minutes, SANE_MINUTES)
                        and why is None),
        # Which figure was impossible, when one was. `suspect` alone says a row
        # is not to be trusted without saying what to go and look at, and the
        # three kinds are not the same problem: a lost decimal point in the pay
        # is a reader bug, an implied 120mph is a misread time, and a receipt on
        # the screen is not an offer at all.
        'doubt': why,
        # ...and for the one kind of doubt that is about a leg rather than a
        # figure, how much of the journey never got timed. Without it the row
        # says "leg" and a reader months later has no way to tell a missing walk
        # to the door from a missing trip — which is the difference between a
        # reading that was nearly right and one that was out by a factor of
        # eight. None on every other row, including every row already on disk.
        #
        # Taken as it comes rather than re-tested against `why` here. rate()
        # already sets this only for the verdict it belongs to, so a second
        # `if why == 'leg'` cannot change any answer — it would be a guard no
        # input can reach, which is a guard no check can fail on. That is also
        # the fault this whole field was added to fix: two places working out
        # the same thing, and only one of them right.
        'untimedMiles': rate.get('untimedMiles'),
        # --- where it went ----------------------------------------------------
        # The one thing this file used to refuse on purpose, and the driver
        # asked for it: without somewhere named, an offer months later is a row
        # of numbers that cannot be matched to a job anybody remembers.
        #
        # Only what the card printed against an anchor it prints too — a
        # merchant behind "Pickup", an address after a leg — never free text off
        # the map. It stays a fair trade to be aware of: this is a record of
        # where the driver was and when, it lives on a card in a vehicle and is
        # copied to a machine at home, and `"keepPlaces": false` in the settings
        # turns it off, with the position above, and touches nothing else.
        'places': list(places or []),
        # Which of those is which. `places` is what the card printed and is what
        # the offers page shows; these two say which end is the shop and which
        # is somebody's front door, which is the whole basis on which a second
        # order gets judged against the one already in the car. Derived here
        # rather than carried from the reading so that a row rebuilt from a
        # trimmed `places` list stays consistent with it. See OP.find_dropoff.
        'pickup': OP.find_pickup(places, _ends),
        # The card's TEXT goes with it. Without it the "a place the card
        # labelled Pickup is a pickup" rule cannot run, and on the commonest
        # delivery card - "@ Pickup Crumbl / Customer dropoff", which names no
        # address at all - the row recorded the restaurant as the destination.
        # parse() has always passed the text and got None; this call did not,
        # so the stored row and the live reading disagreed about the same card,
        # and the stored one is what the offers page shows and what a replayed
        # stacking answer would compare.
        'dropoff': OP.find_dropoff(places, parsed.get('text'), _ends),
        # A delivery deadline, as minutes since midnight, and whether the time
        # this offer was judged over came from that rather than from a stated
        # duration. Different claims about the same field, and a record that
        # cannot tell them apart cannot be argued with later.
        'deliverBy': parsed.get('deliverBy'),
        'fromDeadline': bool(rate.get('fromDeadline')),
        'ms': _round(ms, 0),
        'content': list(content_of(parsed, places)),
    }


def _within(value, bounds):
    return isinstance(value, (int, float)) and bounds[0] <= value <= bounds[1]


def _places_agree(read, kept):
    """Whether two lists of places could be one card's, where both have any.

    One list must be the other read again, each of its entries the same place
    (OP.same_place, the rule the union across frames already uses) as one of
    the other's. Either way round, because a frame that missed an address is
    not evidence there was none — so a card read with its shop alone agrees
    with the same card read with its shop and its dropoff, and two cards from
    one shop going to two different doors do not. A side that named nothing
    is covered by anything, which is "where both have any" without a branch
    of its own.
    """
    def covered(xs, ys):
        return all(any(OP.same_place(x, y) for y in ys) for x in xs)
    return covered(read, kept) or covered(kept, read)


def _cents(pay):
    return 'x' if pay is None else str(int(round(pay * 100)))


def _round(value, places):
    if not isinstance(value, (int, float)):
        return None
    return round(value, places) if places else int(round(value))


# The fields a position is written as, in this order, on an offer row and on
# the offer line scan_pi.py prints. One list, so the two cannot drift.
FIX_FIELDS = ('lat', 'lon', 'gpsAge', 'gpsErr', 'gpsMode', 'gpsOk', 'gpsWhy')


def fix_fields(where, keep_places=True):
    """A fix from gps.Phone, as the seven fields in FIX_FIELDS.

    All None when there is no position — no `--gps`, no answer, a stale fix,
    half a coordinate — and all None under `"keepPlaces": false`, which is a
    choice not to keep where the driver was.

    `gpsOk` and `gpsWhy` are COPIED from the fix, never worked out here: the
    gate is gps.usable(), and Phone puts its answer on every fix it hands out
    as `ok` and `why`. A dict handed in from anywhere else carries no answer,
    and is written as not usable with no reason — nobody judged it, so nothing
    may be shown or compared from it. Every reader of these rows asks `gpsOk`
    and nothing else; see MV.fixOf.

    Both or neither for the coordinate. Half a coordinate is not half a
    position, it is no position with a number attached — and a `lat` on its
    own is exactly the shape a reader would test for before drawing a pin.
    gps.py cannot produce one, because parse_line refuses a fix missing either
    half; this is the same rule stated where the row is built, so that a
    caller handing over a dict from somewhere else cannot write one in. And
    nothing about a fix is written without the fix: an age, an error or an
    answer with no coordinate under it is a number in a column that reads as a
    GPS having worked.
    """
    lat, lon = _pair(where, 'lat'), _pair(where, 'lon')
    if lat is None or not keep_places:
        return dict.fromkeys(FIX_FIELDS)
    mode = where.get('mode')
    ok = where.get('ok') is True
    return {'lat': lat, 'lon': lon,
            'gpsAge': _round(where.get('ageSeconds'), 1),
            'gpsErr': _round(where.get('err'), 1),
            'gpsMode': (mode if isinstance(mode, int)
                        and not isinstance(mode, bool) else None),
            'gpsOk': ok,
            'gpsWhy': None if ok else where.get('why')}


def _pair(where, which):
    """One half of a coordinate, and only when the other half is there too.

    Five decimal places is about a metre — finer than anything here asks, and
    small enough to keep a row a row. Booleans are excluded explicitly because
    `isinstance(True, int)` is True in Python, and a `lat: true` sailing through
    into a pin is the kind of thing that only shows up on a map.
    """
    if not isinstance(where, dict):
        return None
    lat, lon = where.get('lat'), where.get('lon')
    for v in (lat, lon):
        if not isinstance(v, (int, float)) or isinstance(v, bool):
            return None
    return _round(lat if which == 'lat' else lon, 5)
