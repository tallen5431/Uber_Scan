#!/usr/bin/env python3
"""Push this rig's offers to a machine that is not in the car.

    python3 rpi/sync.py --to http://nuc.lan:8080

The journal is the one irreplaceable thing here — 5.7MB a week of driving, as
measured in journal.py's WEEK_BYTES — and until this existed there was exactly
one copy of it, on an SD card, in a vehicle. The
scanner can be reflashed in an afternoon; a year of what the work actually paid
cannot be got back.

Run from a timer, never from the scan loop. The loop's whole budget is a few
hundred milliseconds and it must not spend any of it waiting on a network: a
cellular stall while an offer is on the screen is exactly the delay this project
has spent its time removing.

Being out of range is not an error. A car is offline most of the time, so a
failure to connect exits 0 and says so once — a timer that reports a fault every
ten minutes for a normal condition is a timer nobody reads.

WHAT MAKES THIS SAFE TO RUN AT ANY TIME
Every row carries an `id` and a `seq`, and the far end appends only the pairs it
has never seen. So this can send the same rows twice, or a hundred times, and
the result is the same. There is no stored offset to drift out of step, nothing
to repair after a connection drops half way, and no state on this side at all
beyond the journal itself. It can be interrupted, restarted, or run from a
restored backup, and it converges.
"""

import argparse
import json
import os
import sys
import time
import urllib.error
import urllib.request

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import journal as JR                                          # noqa: E402
import lite as LT                                             # noqa: E402

DEFAULT_CONFIG = os.path.join(os.path.dirname(os.path.abspath(__file__)),
                              'config.json')

# How far back to start from, relative to what the far end already has.
#
# Overlap rather than an exact watermark, because the two clocks are not the
# same clock and a row can be written while a request is in flight. Re-sending
# an hour of rows costs a few kilobytes and the far end discards them; missing
# one loses an offer permanently.
OVERLAP_MS = 60 * 60 * 1000

# What to send when the far end CANNOT SAY what it has.
#
# It said "has nothing, or cannot say" and did both, and the first half was a
# fault: a copy that holds no offers is not a guess to be bounded, it is a fresh
# install — the premise of this whole tool, and of the documented `COPY=`
# migration that points JOURNAL at a new empty file. Bounded to thirty days, a
# rig holding 905 offers over 90 days sent 302 on the first tick and nothing ever
# again, exit 0 and the stamp refreshed, because the shortfall check windows this
# rig's own count the same way and so cannot see what the window left out. That
# case takes `floor = 0` now; see the branch in main().
#
# What is left for this constant is the case it is actually for: a copy whose
# reply carries no `offers` at all, an older build that cannot be asked. A
# bounded guess beats both a silent nothing and a year on the wire.
FIRST_RUN_DAYS = 30

# Where a successful run leaves its mark: beside the journal, as
# `<journal>.synced`, holding when the copy was last reached and what it held.
# The sync keeps no state of its own on purpose — but "when did the copy last
# answer" is not sync state, it is the one fact about the backup that the
# owner cannot otherwise get. A copy machine that rebooted, or dropped off
# the VPN, looked exactly like a car out of range: every tick said "did not
# answer" under --quiet, exited 0, and the timer looked healthy for ever.
# doctor.py reads this and says how old the backup is.
def stamp_path(journal):
    return journal + '.synced'


def stamp(journal, to, have):
    try:
        # A name of its own per process. The ten-minute timer and a hand-run
        # `--all` overlap — sync.py's own stderr tells the operator to do
        # exactly that — and two writes into one fixed `<journal>.synced.part`
        # interleave, so the replace publishes a mixture. The stake here is the
        # smallest of the four sites that had this: `last_synced` below returns
        # None on a ValueError, so a torn stamp degrades to "the copy has never
        # been reached" and doctor.py reports the backup age as unknown rather
        # than wrong. Fixed anyway, because the rule is the rule and one line is
        # cheaper than an entry explaining the exception.
        tmp = '%s.%d.part' % (stamp_path(journal), os.getpid())
        with open(tmp, 'w') as fh:
            json.dump({'at': JR.now_ms(), 'to': to, 'have': have}, fh)
        os.replace(tmp, stamp_path(journal))
    except OSError:
        pass                    # the journal's directory may be read-only here


def last_synced(journal):
    """The stamp as a dict, or None if the copy has never been reached."""
    try:
        with open(stamp_path(journal)) as fh:
            row = json.load(fh)
        return row if isinstance(row, dict) and isinstance(row.get('at'), int) else None
    except (OSError, ValueError):
        return None

TIMEOUT = 20.0


def far_end(base, timeout=TIMEOUT, since=None):
    """What the far end holds and what it can do. None when it will not say.

    `since` asks it to also count the offers it holds at or after that instant,
    which it returns as `offersSince`. That is what makes the shortfall check a
    like-for-like one — see the reconciliation in main(). An older build ignores
    the parameter and simply does not return the key.
    """
    url = base.rstrip('/') + '/api/journal/newest'
    if since:
        url += '?since=%d' % int(since)
    try:
        with urllib.request.urlopen(url, timeout=timeout) as fh:
            body = json.loads(fh.read().decode('utf-8'))
    except (urllib.error.URLError, ValueError, OSError):
        return None
    # Something answered on that port that is not this server — a router's login
    # page, another project's API. Treat it as silence rather than reading
    # fields off it.
    return body if isinstance(body, dict) else None


def newest_at(base, timeout=TIMEOUT):
    """What the far end already holds, in epoch ms. None if it will not say."""
    body = far_end(base, timeout)
    return None if body is None else int(body.get('newest') or 0)


# Before this, a timestamp is not a timestamp. The Pi has no clock of its own:
# it boots in 1970 and jumps forward when the network arrives, and anything read
# in between is on disk stamped with a moment that never happened. The same
# floor server.js and the pages apply, so that "has no date" means one thing
# everywhere.
CLOCK_BELIEVABLE_AFTER = 1735689600000       # 2025-01-01


def chain_of(path, archives=True):
    """The journal files to read, oldest first: `<path>.N` down to `.1`, then
    `<path>` itself.

    `journal.py`'s backstop moves the live file aside at 64MB and keeps every
    roll — `.1` is the newest archive, `.2` the one before it — and until this
    existed nothing in the repository ever read one back. `server.js:2459` stats
    `.1`'s mtime and reads nothing. So `rows_since` and the shortfall count both
    saw the live file alone, and every roll cut the backup's reach.

    Measured against a real `server.js` on a card holding 1,200 offers across two
    rolls — 300 in `.2`, 800 in `.1`, 100 live: `sync.py --all`, whose own help
    says "send the whole journal", **sent 100 of them**, replied "100 were new",
    refreshed the stamp and exited 0. The shortfall repair could not see it
    either, because `mine` counted the same live file, so the two sides agreed.
    1,100 offers existed on exactly one SD card in a vehicle and every
    instrument said the backup was healthy.

    And the roll is routine rather than a once-in-a-rig's-life event. This file's
    own docstring and `journal.py`'s `last()` gave two different yearly sizes,
    the second already past the 64MB cap, so the repository contradicted itself
    about whether its own backstop can fire. Replaying the real week's 1,166
    offers through the real accumulator gives 2.8 rows an offer and 5.7MB a week
    — `journal.WEEK_BYTES`, where the measurement is written up — a roll at
    most every 12 weeks, at least four a year, and sooner and more on a real
    rig, because the replay writes no `seen`, `screen`, `promo`, `pair` or
    `mark` rows.

    `archives=False` for the ordinary ten-minute tick, whose floor is an hour
    before the copy's newest row: an archived row is older than every row in
    the live file, so once the floor is inside the live file reading them would
    be megabytes of parsing to discard. `rows_since` reads them when the floor
    reaches back past the live file's oldest row — 0 for `--all` or a gap the
    tick must close from the start, `since` for a gap inside the window, or an
    ordinary floor that lands just after a roll — which is when what is wanted
    may be sitting in `.1`.
    """
    out = []
    if archives:
        highest = 0
        while os.path.exists('%s.%d' % (path, highest + 1)):
            highest += 1
        # Oldest first, so the rows arrive in the order they were written and a
        # reader of the copy sees one history rather than three shuffled.
        out.extend('%s.%d' % (path, n) for n in range(highest, 0, -1))
    out.append(path)
    return out


def _at(row):
    """A row's `at` as a number to compare, 0 for anything that is not one.

    `(r.get('at') or 0) >= floor` raised TypeError on a row whose `at` was a
    string, ending the run over one odd line. 0 is what server.js counts such a
    row as (its newest/offers fold takes a non-number `at` as 0), and 0 here is
    below CLOCK_BELIEVABLE_AFTER, so the row is sent on every tick like any
    other undated one — the safe side.
    """
    at = row.get('at')
    if isinstance(at, bool) or not isinstance(at, (int, float)):
        return 0
    return at


def scan(path, visit):
    """Hand every row of one journal file to `visit`, streaming. Returns why the
    file could not be read, or None.

    The same reading as `JR.Journal.rows()` — bytes split on the newline, each
    line decoded on its own with `replace`, a line that will not parse skipped,
    a missing file empty and quiet, a file that cannot be opened a reason — but
    without the list. rows() keeps a dict for every line of a file that may be
    64MB; measured over an invented 73MB, 38,000-row file it peaked at 237MB
    resident, and the ten-minute tick did that for every file on the card in
    order to count them. Like rows(), a file that fails part way is answered as
    unread, whatever `visit` was shown before the failure.
    """
    if not os.path.exists(path):
        return None
    try:
        with open(path, 'rb') as fh:
            for raw in fh:
                line = raw.decode('utf-8', 'replace').strip()
                if not line:
                    continue
                try:
                    row = json.loads(line)
                except ValueError:
                    continue
                if isinstance(row, dict):
                    visit(row)
    except Exception as e:
        return str(e) or e.__class__.__name__
    return None


def _believable(at):
    return at >= CLOCK_BELIEVABLE_AFTER


def _wanted(row, floor_ms):
    """At or after the floor, or from before the clock was set."""
    at = _at(row)
    return at >= floor_ms or not _believable(at)


def read_live(path, floor_ms, also=None):
    """The live file's rows at or after `floor_ms` (and every undated one), the
    oldest dated moment in it, and why it could not be read.

    The oldest moment is what tells `rows_since` whether the floor reaches back
    into the archives; see there. `also` is shown every row on the same pass,
    which is how main()'s count and its rows come out of one read.
    """
    kept, oldest = [], [None]

    def visit(row):
        at = _at(row)
        if _believable(at) and (oldest[0] is None or at < oldest[0]):
            oldest[0] = at
        if at >= floor_ms or not _believable(at):
            kept.append(row)
        if also is not None:
            also(row, at)
    unreadable = scan(path, visit)
    if unreadable:
        return [], None, unreadable
    return kept, oldest[0], None


def rows_since(path, floor_ms, damaged=None, live=None):
    """Rows at or after `floor_ms`, oldest first, and why if there are none.

    Returns (rows, why_not). `why_not` is None when the list is the truth and a
    sentence when it is not — the file could not be read at all, so an empty
    list here means "nothing was learned", never "nothing is there".

    Those two used to be the same answer, and the consequence was the worst
    shape this tool has: a journal the reader could not open backed up as an
    empty one, exit 0, "nothing new", and a fresh stamp on the way out — which
    doctor.py then read as a healthy backup made minutes ago. The rig would
    have reported everything fine while nothing was being copied off it.

    Rows from before the clock was set come too, whatever the floor. Their `at`
    is a 1970 moment, so every ordinary tick — whose floor is an hour before the
    copy's newest row, a number in the trillions — stepped straight over them,
    and only a hand-run `--all` ever sent one. The shortfall check could not
    catch it either: both ends count within the same window, and a row with no
    date is in no window on either side, so the counts agreed and nothing was
    missing as far as anything could tell.

    That is the one shape this whole tool exists to prevent. The rig read those
    offers, they are in the file, the offers page tells the driver they are
    "still in the journal file on disk" — and they were on exactly one disk, the
    SD card in the car, which is the thing the backup is for. There are never
    many (one boot's worth, before NTP answers) and the far end stores an
    (id, seq) pair once however often it arrives, so re-offering them on every
    tick costs a few hundred bytes and closes the hole permanently.

    The archives are read when the floor falls before the live file's oldest
    dated row (or the live file has none): only then can a row at or after the
    floor be sitting in `.1`. That used to be `floor == 0` alone, which was
    right while every gap was closed from zero and wrong the moment one is
    closed from `since` instead: the last weeks before a roll are inside the
    thirty-day window and live in `.1`, and a floor of `since` with the
    archives shut would step over exactly them. It also covers the roll that
    lands between two ticks, whose last rows went to `.1` before any tick sent
    them.

    `live` is main()'s own pass over the live file, (rows, oldest, kept_from),
    reused when the floor is no lower than what that pass kept, so the ordinary
    tick parses the live file once rather than twice.
    """
    if live is not None and floor_ms >= live[2]:
        kept = [r for r in live[0] if _wanted(r, floor_ms)]
        oldest, unreadable = live[1], None
    else:
        kept, oldest, unreadable = read_live(path, floor_ms)
    # The LIVE file's failure aborts the run, and only the live file's. That
    # rule is right where it came from — the caller cannot tell an empty list
    # from an unread one, so sending nothing and stamping success is the one
    # failure this tool must not have — and extending it to the archives has a
    # cost the live file does not: a months-old `.2` that will not parse would
    # block every tick for ever, and today's offers would go unbacked because
    # of a file nothing has written to since the spring. Measured: with a `.1`
    # that cannot be opened, the first sync into an empty copy sent NOTHING and
    # exited 1.
    if unreadable:
        return [], unreadable
    archives = floor_ms <= 0 or oldest is None or floor_ms < oldest
    rows = []
    for one in chain_of(path, archives=archives)[:-1]:
        of_this = []
        why = scan(one, lambda r: _wanted(r, floor_ms) and of_this.append(r))
        # A damaged archive is a warning carried back to the caller instead,
        # which says it on stderr — where `--quiet` cannot silence it, because the
        # installed unit runs `--quiet` and stderr is what journalctl keeps.
        # And like rows(), a file that failed part way gave nothing, not half.
        if why:
            if damaged is not None:
                damaged.append('%s (%s)' % (os.path.basename(one), why))
        else:
            rows.extend(of_this)
    rows.extend(kept)
    return rows, None

def _pair(row):
    """The (id, seq) the copy files a kindless row under, or None for a row it
    refuses as malformed.

    server.js syncKey: an id of null, missing or '' is refused, and so is a seq
    of null or missing; anything else is stored once under ['o', id, seq] however
    often it arrives. Counting lines here instead of those pairs left the rig a
    row ahead for good once one pair was on the card twice — journal.py's
    append() writes the same pair again when the write landed and the fsync
    after it raised, which is a card beginning to fail — and every tick then
    read the copy as short and sent the whole journal, under --quiet, with the
    stamp kept fresh.
    """
    rid, seq = row.get('id'), row.get('seq')
    if rid is None or rid == '' or seq is None:
        return None
    try:
        hash((rid, seq))
        return (rid, seq)
    except TypeError:
        # An id the far end would take that Python cannot hash (a list off some
        # other writer): its JSON is its identity there, so it is here too.
        return json.dumps([rid, seq], sort_keys=True)


def tally_path(journal):
    """Where the archives' offer tallies are kept: `<journal>.tally`."""
    return journal + '.tally'


def _file_key(path):
    # An archive is never written again after the roll; it is only renamed
    # down the chain (`.1` to `.2`), which keeps its size, its mtime and its
    # inode. So those three name its contents through every later roll, and
    # anything else — a restore, an edit by hand — is a different key and is
    # counted afresh.
    st = os.stat(path)
    return '%d:%d:%d' % (st.st_size, st.st_mtime_ns, st.st_ino)


def _archive_offers(path):
    """[id, seq, at] for each pair one archive holds, first sighting kept, or
    None when it could not be read."""
    out, seen = [], set()

    def visit(row):
        if row.get('kind'):
            return
        key = _pair(row)
        if key is None or key in seen:
            return
        seen.add(key)
        out.append([row.get('id'), row.get('seq'), _at(row)])
    return None if scan(path, visit) else out


def _load_tally(journal):
    try:
        with open(tally_path(journal)) as fh:
            body = json.load(fh)
        files = body.get('files') if isinstance(body, dict) else None
        return files if isinstance(files, dict) else {}
    except (OSError, ValueError):
        return {}


def _save_tally(journal, files):
    try:
        tmp = '%s.%d.part' % (tally_path(journal), os.getpid())
        with open(tmp, 'w') as fh:
            json.dump({'v': 1, 'files': files}, fh)
        os.replace(tmp, tally_path(journal))
    except OSError:
        pass                    # a read-only directory: counted again next tick


def offers_held(journal, keep_from=None):
    """Every offer this card holds, as the copy would count them: {pair: at}.
    And, when `keep_from` is given, the live file's rows from then on, for
    `rows_since` to send without reading the file a second time.

    This is the reconciliation's own side, so it reads the whole chain (see
    `chain_of`), and it used to read it as `JR.Journal(one).rows()` — a dict for
    every line of every file, on every ten-minute tick, during shifts. An
    archive does not change after the roll, so its pairs are counted once and
    kept in `<journal>.tally` beside it, and only the live file is parsed each
    time, once, streaming. A tally that cannot be written is only counted again
    next time; one that cannot be read, or is for another file, is ignored.

    Returns (held, live): `live` is (rows, oldest, keep_from) for rows_since,
    or None when it was not asked for or the live file could not be read.
    """
    held = {}

    def take(key, at):
        # The first sighting, because the copy keeps the first it was sent and
        # the rows go oldest first.
        if key is not None and key not in held:
            held[key] = at

    cache, fresh = _load_tally(journal), {}
    for one in chain_of(journal)[:-1]:
        try:
            key = _file_key(one)
        except OSError:
            continue
        triples = cache.get(key)
        if not (isinstance(triples, list)
                and all(isinstance(t, list) and len(t) == 3 for t in triples)):
            triples = _archive_offers(one)
            if triples is None:
                # Unreadable: nothing learned, and rows_since says so on stderr
                # when a run reaches for it. Not kept, so it is tried again.
                continue
        fresh[key] = triples
        for rid, seq, at in triples:
            take(_pair({'id': rid, 'seq': seq}), _at({'at': at}))
    if set(fresh) != set(cache):
        _save_tally(journal, fresh)

    def count(row, at):
        if not row.get('kind'):
            take(_pair(row), at)
    floor = keep_from if keep_from is not None else float('inf')
    kept, oldest, unreadable = read_live(journal, floor, count)
    live = None if (unreadable or keep_from is None) else (kept, oldest, keep_from)
    return held, live


def send_config(base, path, token=None, timeout=TIMEOUT):
    """Keep a copy of the calibration beside the offers. Never fatal.

    400 bytes: the corners, the lens, the flicker-safe exposure and the driver's
    own target and running costs. Not irreplaceable the way the journal is —
    every number in it can be measured again — but re-aiming a camera at the
    roadside is an afternoon, and it is small enough that there is no reason to
    make anyone spend one.

    Failures here are reported and shrugged off. The journal is the thing worth
    a non-zero exit; this is a convenience riding along with it.
    """
    try:
        with open(path, 'rb') as fh:
            body = fh.read()
        json.loads(body.decode('utf-8'))      # do not upload something unreadable
    except (IOError, OSError, ValueError, UnicodeDecodeError) as e:
        return {'ok': False, 'error': str(e)}
    request = urllib.request.Request(
        base.rstrip('/') + '/api/config/backup', data=body, method='POST',
        headers={'Content-Type': 'application/json'})
    if token:
        request.add_header('X-Sync-Token', token)
    try:
        with urllib.request.urlopen(request, timeout=timeout) as fh:
            return json.loads(fh.read().decode('utf-8'))
    except urllib.error.HTTPError as e:
        # The far end said no and said why in the body. Without this the driver
        # gets 'HTTP Error 500: Internal Server Error' — true, and useless — and
        # has to go and read a log on the other machine to learn that a
        # directory was not writable. The offers already report the reason; the
        # calibration was doing the older, worse thing beside them.
        detail = e.read()[:200].decode('utf-8', 'replace')
        try:
            detail = json.loads(detail).get('error') or detail
        except ValueError:
            pass
        return {'ok': False, 'error': 'HTTP %s %s' % (e.code, detail)}
    except (urllib.error.URLError, OSError, ValueError) as e:
        return {'ok': False, 'error': str(e)}


# How big a POST may get.
#
# The far end refuses a body over 8MB. What made that worth bounding on this
# side rather than documenting is how it failed: the far end reset the
# connection, a reset is indistinguishable here from being out of range, and
# being out of range is normal in a car and exits 0. So the only backup of the
# only irreplaceable thing on the rig would stop working, permanently, and say
# it had worked. (The reset is fixed too — see readBody in server.js — but a
# copy at home is not necessarily running today's build, and the sender is the
# end that can be sure.)
#
# This used to be a count of rows: 2000, chosen against "a row is a few hundred
# bytes". That is one limit written in two units, with nothing holding the two
# together. A measured row carrying two addresses and its OCR text is 1062
# bytes, so 2000 of them is 2MB and the margin was real — but it was a margin
# nobody could see from either constant, and a row is not a fixed size. It grows
# every time a field is added to what is worth keeping: `places`, `text`,
# `untimedMiles` and `mergedFrom` all arrived after that 2000 was chosen. The
# chunk is now measured in the same unit as the cap it has to fit inside, so the
# question is answered by arithmetic instead of by an estimate that ages.
#
# Half the far end's cap, because the far end compares CHARACTERS (`text.length`
# on a utf-8-decoded body) and this counts BYTES. Bytes are never fewer, so
# counting here is already the safe side; the other half is room for the far end
# to be an older or a differently configured build.
#
# Each POST stays idempotent on its own — the far end appends only (id, seq)
# pairs it has never seen — so an interrupted run leaves the copy consistent and
# the next tick picks up from there.
MAX_CHUNK_BYTES = 4 * 1024 * 1024


def chunks(rows, cap=None):
    """Split rows into POST bodies, each at most `cap` bytes.

    Always yields at least one row per body, even one whose own line is over the
    cap: dropping it would lose a row silently, and sending it gets a readable
    refusal out of the far end that exits non-zero and names the problem. A
    chunker that skipped it instead would be the same silent-success failure this
    whole limit exists to prevent, just one row further along.
    """
    cap = MAX_CHUNK_BYTES if cap is None else cap
    part, size = [], 0
    for row in rows:
        line = (json.dumps(row, sort_keys=True) + '\n').encode('utf-8')
        if part and size + len(line) > cap:
            yield part
            part, size = [], 0
        part.append(row)
        size += len(line)
    if part:
        yield part


def send(base, rows, token=None, timeout=TIMEOUT):
    """POST rows as newline-delimited JSON, in chunks. Returns the summary."""
    total = {'added': 0, 'malformed': 0, 'have': None}
    for part in chunks(rows):
        body = ('\n'.join(json.dumps(r, sort_keys=True) for r in part)
                + '\n').encode('utf-8')
        request = urllib.request.Request(
            base.rstrip('/') + '/api/journal/ingest', data=body, method='POST',
            headers={'Content-Type': 'application/x-ndjson'})
        if token:
            request.add_header('X-Sync-Token', token)
        with urllib.request.urlopen(request, timeout=timeout) as fh:
            result = json.loads(fh.read().decode('utf-8'))
        total['added'] += result.get('added') or 0
        total['malformed'] += result.get('malformed') or 0
        # The last chunk's count is the one that is true, since each is applied
        # before the next is sent.
        if result.get('have') is not None:
            total['have'] = result.get('have')
    return total


def pull_notes(far, local, floor_ms, token=None, timeout=TIMEOUT):
    """Bring the driver's own tags back from the copy. Never fatal.

    The sync ran one way. A tick made on the copy at home — the likelier place
    to review a week, on a monitor rather than an 800x480 panel — stayed there,
    and the rig's offers page showed that week untagged. This asks the copy for
    its `mark` and `rule` rows since the same floor the offers went from, and
    hands them to this rig's own server through the same ingest door the copy
    uses, so the de-duplication is the one syncKey in server.js and not a
    second copy of it here. Sent twice, a tag is stored once.

    Returns (pulled, added, why): how many the copy offered, how many this
    rig had not seen, and a sentence when nothing could be done. A copy on an
    older build has no such door and answers 404, which is the same as having
    nothing to say.
    """
    try:
        with urllib.request.urlopen(
                far.rstrip('/') + '/api/journal/notes?since=%d' % max(0, int(floor_ms)),
                timeout=timeout) as fh:
            body = json.loads(fh.read().decode('utf-8'))
    except (urllib.error.URLError, ValueError, OSError):
        return 0, 0, None
    notes = body.get('notes') if isinstance(body, dict) else None
    if not isinstance(notes, list) or not notes:
        return 0, 0, None
    if not local:
        return len(notes), 0, 'no local server to hand them to'
    try:
        result = send(local, notes, token=token, timeout=timeout)
    except (urllib.error.URLError, ValueError, OSError) as e:
        return len(notes), 0, "this rig's own server did not answer (%s)" % e
    return len(notes), result.get('added') or 0, None


def main():
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--to', default=os.environ.get('SYNC_TO'),
                    help='base URL of the machine keeping the copy, '
                         'e.g. http://nuc.lan:8080 (or set SYNC_TO)')
    ap.add_argument('--journal', default=JR.DEFAULT_PATH)
    ap.add_argument('--token', default=os.environ.get('SYNC_TOKEN'),
                    help='only needed if the far end sets SYNC_TOKEN')
    ap.add_argument('--days', type=int, default=FIRST_RUN_DAYS,
                    help='how far back to go when the far end has nothing')
    ap.add_argument('--all', action='store_true',
                    help='send the whole journal, and ask the copy for every '
                         'tag it has; safe, just slower')
    ap.add_argument('--config', default=DEFAULT_CONFIG,
                    help='calibration to keep a copy of alongside the offers')
    ap.add_argument('--no-config', action='store_true',
                    help='send only the offers')
    ap.add_argument('--local', default=os.environ.get('SYNC_LOCAL', 'http://127.0.0.1:8080'),
                    help="this rig's own server, which the driver's tags made "
                         'on the copy are handed to (or set SYNC_LOCAL)')
    ap.add_argument('--no-pull', action='store_true',
                    help='send only; do not bring tags back from the copy')
    ap.add_argument('--quiet', action='store_true')
    args = ap.parse_args()

    # The lite edition keeps its offers log on the rig and sends it nowhere
    # (rpi/lite.py, CLAUDE.md): there is no copy machine in a lite install, and
    # lite/install.sh installs no timer. Said and exit 0 rather than refused,
    # so a timer left over from a full install is a quiet no-op and not a
    # fault reported every ten minutes. LITE=0 sends anyway.
    if LT.on_file(args.config):
        if not args.quiet:
            print('lite edition: the journal stays on this rig - nothing sent')
        return 0

    if not args.to:
        sys.exit('nowhere to send to — pass --to or set SYNC_TO')

    def say(message):
        if not args.quiet:
            print(message)

    if not os.path.exists(args.journal):
        say('no journal at %s yet — nothing to send' % args.journal)
        return 0

    far = far_end(args.to)
    # A far end that answers and says it cannot read its own journal is a
    # different thing from one that does not answer, and only one of them is
    # normal. Sending into it would append rows it cannot de-duplicate against,
    # so every tick would add another copy of everything and report success.
    if far is not None and far.get('readable') is False:
        # stderr and not say(): --quiet is for the routine chatter of a timer
        # that runs every ten minutes, and this is a standing fault at the other
        # end that nobody will otherwise see. It is also the one the install
        # gate has to catch, since a backup that cannot merge is not a backup.
        print('%s is reachable but cannot read its own journal (%s). Sending '
              'nothing: it could not tell a new row from one it already has, so '
              'every upload would append another copy of everything and report '
              'success. Fix that end before trusting this backup.'
              % (args.to, far.get('error') or 'unknown'), file=sys.stderr)
        return 1
    newest = None if far is None else int(far.get('newest') or 0)
    if newest is None:
        # Unreachable, or something there that is not this server. Normal in a
        # car; not worth a non-zero exit that a timer will report as a fault.
        say('%s did not answer — will try again next time' % args.to)
        return 0

    # Every offer this rig holds, and every offer the copy holds. If the copy
    # holds fewer, something was missed — a run that died half way, a clock that
    # went backwards, a card restored from an older backup — and resuming from
    # an hour before its newest row would step straight over the gap and never
    # come back to it. Counting is the cheapest possible reconciliation: two
    # integers, already in a reply the sync makes anyway, and it turns "somebody
    # has to notice and run --all" into something that repairs itself on the
    # next tick.
    #
    # Counted against the same moment, though, or the count is not a
    # reconciliation at all. `newest` was fetched at the top of this run, so it
    # describes the copy as it was *then* — and during a shift this rig appends
    # rows continuously, a median half a minute apart. Comparing every row held
    # now against a count taken a moment ago makes this shift's own rows look
    # like a gap, so every tick declared a shortfall and re-sent the entire
    # journal. On a long enough history that body passes the far end's 8MB
    # limit, the POST is reset, the reset is indistinguishable from being out of
    # range, and the sync reports success and backs up nothing — for good, and
    # silently, which is the worst way for the only backup to fail.
    # Over the archives too, for the reason `chain_of` gives: counted on the
    # live file alone, a rolled card agrees with a copy that holds a fraction of
    # it, so the shortfall the count exists to find is exactly the one it cannot
    # see. This is the reconciliation, so it reads everything the card holds.
    #
    # Counted as the copy counts: one per (id, seq) pair it would store, not one
    # per line (see `_pair`). And read once — the archives from their tally, the
    # live file streamed, keeping the rows an ordinary tick will send.
    held_at, live = offers_held(args.journal,
                                keep_from=newest - OVERLAP_MS if newest else None)
    # ...inside the window --days asked for. The first tick sent thirty days
    # as promised and the second saw the rig holding more offers than the
    # copy "up to that point" — the older ones, deliberately not sent — and
    # sent everything from the start of the file. Offers older than the
    # window are not a gap.
    #
    # An hour inside the window rather than on its edge: the first tick's
    # floor was taken from this rig's clock at the moment it ran, and
    # `newest` is the copy's newest row, so the two edges are never the same
    # instant and a row sitting between them would read as a gap for ever.
    since = newest - args.days * 86400000 + OVERLAP_MS if args.days else 0
    settled = sum(1 for at in held_at.values() if since <= at <= newest)
    # ...and all-time, up to the same instant. Bounded by `newest` for the
    # reason the window is: a row written after the copy's count was taken is
    # this shift's, not a gap. Undated rows stay counted, at 0, as the copy
    # counts them.
    settled_all = sum(1 for at in held_at.values() if at <= newest)

    # ...and the copy's count over the SAME window, which is the half that was
    # missing and the reason this stopped working at all.
    #
    # Windowing only this side compares a thirty-day count against the copy's
    # all-time one. The copy at home keeps everything, so its number is always
    # the larger and the shortfall can never be seen: a gap of any size, from
    # any cause, stays open for ever while both ends report success. The
    # ordinary floor is an hour before the copy's newest row, so nothing older
    # than that is ever revisited, and the journal cannot be regenerated.
    #
    # Fetched in a second call because the window is anchored to the copy's
    # newest row, which the first call is what tells us. A ten-minute timer can
    # afford one more request; getting this wrong costs the backup.
    theirs = far.get('offers')
    windowed = far_end(args.to, since=since) if since else None
    theirs_window = windowed.get('offersSince') if isinstance(windowed, dict) else None

    # Which comparison found the gap decides where it is closed from. The
    # window's can only be missing rows at or after `since`, so it sends from
    # there; the two all-time ones cannot say where theirs is, so they send
    # from the start.
    narrow = False
    if isinstance(theirs_window, int):
        short = narrow = settled > theirs_window
        behind, held = theirs_window, settled
    else:
        # An older copy that does not understand the window, or no window at
        # all because --days was 0. Fall back to comparing whole files, which
        # is what this did before the window existed: it can re-send a history
        # the copy was never offered, but it never misses a real gap. Being
        # noisy is recoverable; being blind is not.
        short = (isinstance(theirs, int) and settled_all > theirs)
        behind, held = theirs, settled_all

    # ...and a rolled card cannot be reconciled through the window at all, which
    # is why this second comparison exists beside it. Every archived row is
    # older than `--days` by construction — a roll takes about three months of
    # driving to fill — so `settled`, which counts only inside the window, sees
    # ten rows against the copy's ten and calls it even while fifty sit in `.1`.
    # Verified: without this the ordinary tick sends nothing after a roll and
    # only a hand-run `--all` ever closes it.
    #
    # An all-time count, and only when the card has actually rolled, so the
    # ordinary un-rolled rig is untouched. It fires once — after it, the two
    # numbers are equal and it stays quiet.
    #
    # Up to `newest`, which it was not: it compared every row on the card now
    # with the copy's count from the top of the run, so once a card had rolled,
    # every tick with one new offer in it read as a gap and sent every archive
    # and the live file again. Simulated with invented rows, 50 in `.1` and 10
    # live, all on the copy, then one new offer: "holds 60 offers and this rig
    # holds 61", and 61 rows sent for 1. A rolled card is 64MB a file, over a
    # phone's hotspot, every ten minutes of a shift — and the newest rows ride
    # in the last POST, the one a car leaving coverage loses.
    rolled = len(chain_of(args.journal)) > 1
    if not short and rolled and isinstance(theirs, int) and settled_all > theirs:
        short, narrow = True, False
        behind, held = theirs, settled_all

    if args.all:
        floor = 0
    elif short:
        floor = since if narrow else 0
        # stderr and not say(): a gap in the only backup is not the routine
        # chatter --quiet is for, and a gap that re-opens every tick is a fault
        # somebody has to hear about — it was through say() that the re-send
        # above went unseen.
        print('%s holds %d offers and this rig holds %d up to that point — '
              'sending %s to close the gap'
              % (args.to, behind, held,
                 'from %s' % time.strftime('%Y-%m-%d %H:%M',
                                           time.localtime(floor / 1000.0))
                 if floor else 'everything'), file=sys.stderr)
    elif newest:
        floor = newest - OVERLAP_MS
    elif theirs == 0:
        # A copy that holds NOTHING gets the whole journal, once.
        #
        # `--days` is for the case below this: a copy that cannot say what it
        # has, where a bounded guess beats both a silent nothing and a year on
        # the wire. A copy that CAN say, and says zero, is not a guess — it is a
        # fresh install, which is the premise of this whole tool ("until this
        # existed there was exactly one copy of it, on an SD card, in a
        # vehicle") and the documented `COPY=` migration, which points JOURNAL
        # at a new empty file.
        #
        # Measured against a real server, 905 offers spanning 90 days with the
        # newest a minute old — the normal mid-shift tick: tick one sent 302 and
        # the next three sent nothing, for ever. 603 offers on exactly one disk,
        # exit 0, stamp refreshed. It cannot repair itself either, and that is
        # structural rather than bad luck: `settled` counts the rig's rows inside
        # the same window the first tick used, so the rows the window excluded
        # are excluded from the rig's own side of the comparison and the two
        # numbers agree. It converges only when the newest row is hours old,
        # because then `since` lands before the first floor and the band between
        # them reads as a gap — so it repairs itself exactly when the rig is NOT
        # scanning, which is not when the timer runs.
        #
        # A roll is 64MB — about twelve weeks at journal.WEEK_BYTES' 5.7MB a
        # week — and `chunks()` already splits the body at 4MB, so the whole
        # history is paid once, about sixteen POSTs to a roll.
        floor = 0
    else:
        floor = JR.now_ms() - args.days * 86400000

    if not args.no_config and os.path.exists(args.config):
        backup = send_config(args.to, args.config, token=args.token)
        if backup.get('ok') and backup.get('changed'):
            say('calibration copied across')
        elif not backup.get('ok'):
            say('could not copy the calibration (%s) — the offers still went'
                % backup.get('error'))

    # The other direction, and before the "nothing to send" exit below rather
    # than after the send: a week of ticks made at home while the car sat
    # idle is exactly the run that has nothing to push and everything to pull.
    # From the same floor the offers go from, for the same reason — overlap
    # is cheap and the door on this side stores a tag once however often it
    # arrives.
    if not args.no_pull:
        pulled, came, why = pull_notes(args.to, args.local, floor, token=args.token)
        if why:
            # stderr and not say(): this rig's own server not answering is a
            # standing fault, not the routine chatter of a timer in a car —
            # the copy had tags to give and they will never arrive until
            # somebody hears about it, and --quiet is what the timer runs with.
            # And how to get them once it is answering: the floor moves with
            # the copy's newest offer, so a tag left behind for more than an
            # hour of driving is below every later run's floor and only a
            # run from zero — --all — reaches it again.
            print('%d tag(s) made on the copy were not brought back: %s. '
                  'Is the server running here, and is --local (or SYNC_LOCAL) '
                  'its address? Once it answers, run this once with --all, '
                  'which asks the copy for everything.'
                  % (pulled, why), file=sys.stderr)
        elif came:
            say('%d tag(s) made on the copy came back, %d new here' % (pulled, came))

    damaged = []
    rows, unreadable = rows_since(args.journal, floor, damaged, live=live)
    if damaged:
        # Not fatal, and not silent either. What is on the card and cannot be
        # read will never reach the copy, so this is the only notice that exists
        # for it — and the rows that CAN be read still go, because a damaged
        # archive from the spring must not cost tonight's offers their backup.
        print('%d rolled journal file(s) could not be read and were left out: '
              '%s. Everything readable was sent. Those offers exist only on this '
              'card until the file is repaired or removed.'
              % (len(damaged), ', '.join(damaged)), file=sys.stderr)
    if unreadable:
        # No stamp, and a non-zero exit. Stamping here would tell doctor.py the
        # offers were backed up minutes ago, which is exactly the sentence a
        # driver would act on by not worrying.
        print('the journal could not be read (%s) — nothing was sent, and the '
              'backup stamp has been left alone so this does not look like a '
              'successful run. Check %s can be read: ls -l %s'
              % (unreadable, args.journal, args.journal), file=sys.stderr)
        return 1
    if not rows:
        say('nothing new since %s' % time.strftime('%Y-%m-%d %H:%M',
                                                   time.localtime(floor / 1000.0)))
        stamp(args.journal, args.to, far.get('have'))
        return 0

    try:
        result = send(args.to, rows, token=args.token)
    except urllib.error.HTTPError as e:
        # A real answer that says no — a token that does not match, a body over
        # the cap, somewhere it cannot write. Worth a non-zero exit, because
        # retrying will not fix any of them.
        detail = e.read()[:200].decode('utf-8', 'replace')
        print('%s refused the upload: HTTP %s %s' % (args.to, e.code, detail),
              file=sys.stderr)
        # Say which end is behind, rather than leaving somebody to notice that an
        # error message is missing a detail. An older build cannot create the
        # directory its journal lives in and does not name the errno when it
        # fails, so the two symptoms arrive together and neither explains itself.
        if 'mkdir' not in (far.get('can') or []):
            print('  the machine keeping the copy is running an older build of '
                  'this server: it cannot create the directory JOURNAL points '
                  'at. Pull and restart it there, then run this again.',
                  file=sys.stderr)
        return 1
    except (urllib.error.URLError, OSError) as e:
        say('lost the connection to %s (%s) — will try again next time'
            % (args.to, e))
        return 0

    say('sent %d row(s), %d were new, %s now holds %s'
        % (len(rows), result.get('added', 0), args.to, result.get('have', '?')))
    stamp(args.journal, args.to, result.get('have'))
    if result.get('malformed'):
        print('%d row(s) were refused as malformed' % result['malformed'],
              file=sys.stderr)
    # Stamped either way, because the stamp's claim is "the copy was reached and
    # given what could be read", and that is true — tonight's offers are on the
    # copy. But `--all` says "send the whole journal", and with an archive it
    # could not read it did not, so it reports a failure while the ordinary tick
    # reports the success it actually had. The ordinary tick's job is today's
    # rows; `--all`'s job is all of them.
    if damaged and args.all:
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
