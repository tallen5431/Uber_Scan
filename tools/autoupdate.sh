#!/usr/bin/env bash
# The checkout brought up to date by itself, at night, or left exactly as it was.
#
#   bash tools/autoupdate.sh               (from uberscan-update.timer; see
#                                           tools/install-autoupdate.sh)
#   bash tools/autoupdate.sh --dry-run     every check and the fetch, then says
#                                          what it would do; changes nothing
#   bash tools/autoupdate.sh --status      the last outcome, in words
#
# Until this, every change reached the rig and the NucBox only when the owner
# remembered to `git pull` and restart each by hand (the owner's standing rule,
# CLAUDE.md "Hands free": a timer over a step somebody has to remember, and
# anything automatic fails safe). So this does that pull, and every way it can
# go wrong ends in one of four words, written to rpi/update-status.json and to
# the journal (journalctl -u uberscan-update):
#
#   updated      fetched BRANCH, fast-forwarded, restarted, and the server
#                answered as the new code
#   current      nothing new on BRANCH
#   skipped      and why: a shift (an order held, an offer or a reading in the
#                last QUIET_MIN minutes, the car moving), a server that did not
#                answer, local changes, a branch that cannot fast-forward, the
#                lock held, a dependency change, a commit rolled back before
#   rolled back  the new code did not answer (or its scanner fell over): the
#                checkout reset to the exact commit it was at, restarted again.
#                A run cut short between its merge and its health check (the
#                car switched off) leaves the merge "pending" in the status
#                file, and the next run finishes it: kept if the server
#                passes the health check (answers as a process started after
#                the merge, is the same process HEALTH_SETTLE later, its
#                scanner not falling over), rolled back if it does not
#
# What it never does: stash, reset, clean or check out anything but a rollback
# of its own merge; install a package; switch branches; touch the phone. A tree
# with local changes is skipped and said, never tidied.
#
# When it runs is the timer's. The NucBox's is nightly: 04:20 plus up to ten
# minutes, just after the 4am driver-day turn and well clear of
# places_nightly.sh at 05:17, whose lock it also takes. The rig's is hourly,
# because a Pi in a car is off at 04:20 nearly every night: it takes its
# chance whenever it has been powered, quiet and still for the window — parked
# with the engine running, on a charger at home — inside UPDATE_HOURS, at most
# once a driver day. Each hour that is not such a time is a skip like any
# other; the two that are only the clock (outside UPDATE_HOURS, already updated
# today) go to the journal alone and leave the status file saying what last
# happened, rather than "not now" twenty-three times a day.
#
# SETTINGS, from the environment or from a file of KEY=value lines (default
# /etc/uberscan/autoupdate.env, which tools/install-autoupdate.sh writes, or
# AUTOUPDATE_ENV). The environment wins over the file.
#   ROLE            rig (default) or nucbox. The rig is asked whether a shift is
#                   on and restarts uberscan.service; the NucBox has no scanner,
#                   so it is asked only whether it answers, and runs RESTART_CMD
#   ENABLED         1 (default); 0 records "skipped: turned off" and does nothing
#   BRANCH          the branch followed, default main (the gated one); the
#                   checkout must already be on it. Only this branch is fetched
#   REMOTE          default origin
#   PORT            the server's port: 8080 on the rig, 8082 on the NucBox
#   RESTART_CMD     run with bash -c after the merge (and after a rollback). On
#                   the rig, unset: systemctl restart uberscan.service, and
#                   uberscan-kiosk.service too where lite/install.sh made one.
#                   On the NucBox it is required: the manager's own command
#   ALSO_RESTART    systemd units restarted after the server and again after a
#                   rollback, space-separated (e.g. uberscan-streets.service, the
#                   NucBox's streets relay, which runs from this same checkout
#                   and kept the old code past every update). Each must be
#                   active and stay so for ALSO_SETTLE seconds, or the update
#                   rolls back. As root directly; otherwise `sudo -n`, which
#                   tools/install-autoupdate.sh allows for exactly these units
#   QUIET_MIN       minutes with no offer or reading before it counts as no
#                   shift (default 90). An hour is not enough: a driver online
#                   can wait longer than that between offers, phone in the
#                   mount and car parked. The server must also have been up
#                   that long, since it forgets every age across a restart
#   UPDATE_HOURS    the rig's hours it may update in, local clock, a list of
#                   hours and inclusive ranges that may wrap midnight (default
#                   22-10,14-16: everything but the lunch rush, 11:00-13:59,
#                   and the dinner rush, 17:00-21:59). Empty: any hour. Not
#                   asked on the NucBox, whose timer is its window
#   DAILY_CAP       1 (the rig's default): after an update, none until the next
#                   4am driver-day turn, so a rig on all afternoon restarts once
#                   in it, not every hour a new commit lands. NucBox default 0
#   BOOT_QUIET_MIN  on the rig, minutes since boot before it may act (default
#                   30): a Pi switched on is a shift starting, and its clock
#                   may only just have been set
#   HEALTH_TIMEOUT  seconds the server has to answer after a restart (default 90)
#   HEALTH_SETTLE   seconds it then has to stay up, its scanner too (20 on
#                   both: on the NucBox it was 0, so a server that answered
#                   once and died was kept, see settings())
#   ALSO_SETTLE     seconds each ALSO_RESTART unit must then stay up (default 5)
#   FETCH_TIMEOUT   seconds for the fetch (default 120)
#   VERIFY_SIGNED   1: take a new commit only when `git verify-commit` passes on
#                   it (needs git's signature checking set up for this account);
#                   default 0
#   LOCK            the lock file, default .git/uberscan-update.lock; on the
#                   NucBox the installer points it at places_nightly.sh's
#   STATUS_FILE     default rpi/update-status.json (gitignored, never committed);
#                   the server reads it there, or at its own UPDATE_STATUS
#   REPO            the checkout, default the one this script is in
#   SYNC_UNIT       the rig's sync, skipped round (default uberscan-sync.service)
#   SYSTEMCTL       default systemctl (the tests point it at a stand-in)
#   AUTOUPDATE_NOW  epoch seconds taken as now by the hour and the day gates
#                   and the status file's time (the tests' clock); environment
#                   only

set -u

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
KEYS=" ROLE ENABLED BRANCH REMOTE PORT RESTART_CMD ALSO_RESTART QUIET_MIN UPDATE_HOURS DAILY_CAP BOOT_QUIET_MIN HEALTH_TIMEOUT HEALTH_SETTLE ALSO_SETTLE FETCH_TIMEOUT VERIFY_SIGNED LOCK STATUS_FILE REPO SYNC_UNIT SYSTEMCTL "

load_env() {
    local file="${AUTOUPDATE_ENV:-/etc/uberscan/autoupdate.env}" line key val
    [ -f "$file" ] || return 0
    # Readable by the update's own account alone (it can carry the manager's
    # token): `--status` run by the driver, not root, is answered from the
    # status file without it, and says nothing about a file it was never
    # meant to read (the owner's rig, 9 Dec 2026: "Permission denied").
    [ -r "$file" ] || return 0
    # KEY=value lines only, one level of quotes taken off; the environment
    # wins. One reader for the file, rather than systemd's EnvironmentFile=
    # beside this one: the two disagree about quotes and backslashes, and
    # RESTART_CMD is a command line full of both.
    while IFS= read -r line || [ -n "$line" ]; do
        case "$line" in ''|'#'*) continue ;; esac
        key="${line%%=*}"
        val="${line#*=}"
        case "$KEYS" in *" $key "*) ;; *) continue ;; esac
        case "$val" in
            \"*\") val="${val#\"}"; val="${val%\"}" ;;
            \'*\') val="${val#\'}"; val="${val%\'}" ;;
        esac
        if [ -z "${!key+x}" ]; then
            export "$key=$val"
        fi
    done < "$file"
}

num() { case "$1" in ''|*[!0-9]*) echo "$2" ;; *) echo "$1" ;; esac; }

settings() {
    load_env
    REPO="${REPO:-$(cd "$HERE/.." && pwd)}"
    ROLE="${ROLE:-rig}"
    case "$ROLE" in rig|nucbox) ;; *) echo "autoupdate: ROLE is rig or nucbox (not '$ROLE')" >&2; exit 2 ;; esac
    ENABLED="${ENABLED:-1}"
    BRANCH="${BRANCH:-main}"
    REMOTE="${REMOTE:-origin}"
    if [ "$ROLE" = rig ]; then
        PORT="$(num "${PORT:-}" 8080)"
        BOOT_QUIET_MIN="$(num "${BOOT_QUIET_MIN:-}" 30)"
        HEALTH_SETTLE="$(num "${HEALTH_SETTLE:-}" 20)"
        UPDATE_HOURS="${UPDATE_HOURS-22-10,14-16}"
        DAILY_CAP="${DAILY_CAP:-1}"
    else
        PORT="$(num "${PORT:-}" 8082)"
        BOOT_QUIET_MIN="$(num "${BOOT_QUIET_MIN:-}" 0)"
        # 20, as on the rig, not 0. With 0 healthy() stopped at the first
        # answer from the new process and never made the second look, the
        # only one that catches a commit that listens and then dies (a throw in
        # a timer a second in, on the first /api/food). It was kept as
        # "updated", the manager may not bring it back, and every later night
        # stopped at "the server on port 8082 did not answer" with nothing
        # pending to roll back (the code review of 20 Dec 2026). The streets
        # relay beside it already had ALSO_SETTLE. Twenty seconds at 04:20.
        HEALTH_SETTLE="$(num "${HEALTH_SETTLE:-}" 20)"
        UPDATE_HOURS=""
        DAILY_CAP="${DAILY_CAP:-0}"
    fi
    NOW="$(num "${AUTOUPDATE_NOW:-}" "$(date +%s)")"
    RESTART_CMD="${RESTART_CMD:-}"
    ALSO_RESTART="$(also_units "${ALSO_RESTART:-}")"
    ALSO_FAILED=""
    QUIET_MIN="$(num "${QUIET_MIN:-}" 90)"
    HEALTH_TIMEOUT="$(num "${HEALTH_TIMEOUT:-}" 90)"
    FETCH_TIMEOUT="$(num "${FETCH_TIMEOUT:-}" 120)"
    ALSO_SETTLE="$(num "${ALSO_SETTLE:-}" 5)"
    VERIFY_SIGNED="${VERIFY_SIGNED:-0}"
    LOCK="${LOCK:-$REPO/.git/uberscan-update.lock}"
    STATUS_FILE="${STATUS_FILE:-$REPO/rpi/update-status.json}"
    SYNC_UNIT="${SYNC_UNIT-uberscan-sync.service}"
    SYSTEMCTL="${SYSTEMCTL:-systemctl}"
    BASE="http://127.0.0.1:$PORT"
    # git, and every file this writes in the checkout, as the account that owns
    # the checkout. The rig's unit runs as root, because restarting
    # uberscan.service needs it; a git run as root would leave root-owned
    # objects in .git and a status file the server cannot replace, and the
    # next `git pull` by hand would fail on permissions.
    OWNER="$(stat -c '%U' "$REPO" 2>/dev/null || echo root)"
}

say() { printf 'autoupdate: %s\n' "$*"; }

# ALSO_RESTART's units, each checked and given its .service: a name that is not
# a plain unit name is dropped and said, never handed to systemctl or sudo.
also_units() {
    local u out=""
    for u in $1; do
        case "$u" in
            *[!A-Za-z0-9@_.:-]*|-*) echo "autoupdate: ALSO_RESTART: '$u' is not a unit name, left out" >&2; continue ;;
        esac
        case "$u" in *.service) ;; *.*) echo "autoupdate: ALSO_RESTART: '$u' is not a service, left out" >&2; continue ;; *) u="$u.service" ;; esac
        out="${out:+$out }$u"
    done
    printf '%s' "$out"
}

# Every child is started with the lock's descriptor closed (9>&-). A child
# that outlives this script — a server RESTART_CMD starts in the background, a
# `git gc --auto` that detaches — would otherwise hold the lock for as long as
# it runs, and the nightly report would find it held every night after.
as_owner() {
    if [ "$(id -u)" = 0 ] && [ "$OWNER" != root ]; then
        runuser -u "$OWNER" -- "$@" 9>&-
    else
        "$@" 9>&-
    fi
}

# No prompt ever: a timer has nobody to type a password, and a fetch waiting
# on one would hold the lock until FETCH_TIMEOUT.
g() { as_owner env GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/bin/false SSH_ASKPASS=/bin/false git -C "$REPO" "$@"; }

short() { printf '%s' "${1:0:7}"; }

# The status file: one JSON object, written whole through a temporary and a
# rename, so the server never reads half of one. The rollback's refused commit
# and the last real update are carried over from the file before, so a night
# of "current" does not forget either.
record() {
    local outcome="$1" why="$2" from="${3:-}" to="${4:-}" note="${5:-}" refused="${6:-}" drop="${7:-0}"
    say "$outcome${why:+: $why}${from:+ ($(short "$from")${to:+ -> $(short "$to")})}${note:+; $note}"
    [ "$DRY" = 1 ] && return 0
    as_owner mkdir -p "$(dirname "$STATUS_FILE")" 2>/dev/null
    OUTCOME="$outcome" WHY="$why" FROM="$from" TO="$to" NOTE="$note" REFUSED="$refused" \
    DROP="$drop" BRANCH="$BRANCH" ROLE="$ROLE" COUNT="${COUNT:-}" NOW_S="$NOW" \
    INSTALLERS="${INSTALLERS:-}" UNIT_DIR="${UNIT_DIR:-/etc/systemd/system}" \
    as_owner python3 - "$STATUS_FILE" <<'PY' || say "could not write the status file"
import json, os, sys, time
path = sys.argv[1]
e = os.environ
try:
    with open(path, encoding='utf-8') as f:
        before = json.load(f)
    if not isinstance(before, dict):
        before = {}
except (OSError, ValueError):
    before = {}
now = float(e['NOW_S'])
out = {
    'at': time.strftime('%Y-%m-%d %H:%M:%S', time.localtime(now)),
    'atMs': int(now * 1000),
    'outcome': e['OUTCOME'],
    'why': e['WHY'] or None,
    'from': e['FROM'] or None,
    'to': e['TO'] or None,
    'branch': e['BRANCH'],
    'role': e['ROLE'],
    'note': e['NOTE'] or None,
}
# A few words for /api/status, the outcome first.
words = e['OUTCOME']
if e['OUTCOME'] == 'updated' and e['FROM'] and e['TO']:
    n = e.get('COUNT') or ''
    words = 'updated %s to %s' % (e['FROM'][:7], e['TO'][:7]) + (' (%s commits)' % n if n and n != '1' else '')
elif e['WHY']:
    words = '%s: %s' % (e['OUTCOME'], e['WHY'])
out['words'] = words[:120]
# The commit a rollback refused, until a newer one arrives on the branch.
refused = e['REFUSED'] or (before.get('refused') if e['OUTCOME'] != 'updated' else None)
out['refused'] = refused or None
if e['REFUSED']:
    out['refusedAt'] = out['at']
elif refused:
    out['refusedAt'] = before.get('refusedAt')
if e['OUTCOME'] == 'updated':
    out['lastUpdate'] = {'at': out['at'], 'atMs': out['atMs'], 'from': out['from'], 'to': out['to']}
elif isinstance(before.get('lastUpdate'), dict):
    out['lastUpdate'] = before['lastUpdate']
# A merge whose health check has not answered yet (set_pending): kept through
# any skip until an outcome settles it, so a run turned off or shut out by the
# lock does not forget there is something to check.
if e['OUTCOME'] not in ('updated', 'rolled back') and e.get('DROP') != '1' \
        and isinstance(before.get('pending'), dict):
    out['pending'] = before['pending']
# Installers an update changed, kept until each is re-run. The note above
# lived one record: the next night's "current" wrote over it, so an installer
# changed on Tuesday was forgotten by Wednesday and its unit stayed old with
# nothing saying so. Each is held with the time it was seen and let go by
# itself once the unit it writes is newer than that (it was re-run), or when
# that unit is not on this machine at all (the rig has no food timer, so a
# changed food-refresh.sh is nothing to re-run there). Only an update adds;
# a rollback took the change back out.
UNITS = {
    'rpi/install-service.sh': 'uberscan.service',
    'lite/install.sh': 'uberscan-kiosk.service',
    'tools/install-sync.sh': 'uberscan-sync.service',
    'tools/install-autoupdate.sh': 'uberscan-update.service',
    'tools/food-refresh.sh': 'uberscan-food.service',
}
held = before.get('installers') if isinstance(before.get('installers'), dict) else {}
held = {k: v for k, v in held.items() if k in UNITS and isinstance(v, (int, float))}
if e['OUTCOME'] == 'updated':
    for f in e.get('INSTALLERS', '').split():
        if f in UNITS:
            held[f] = now
for f in list(held):
    try:
        if os.path.getmtime(os.path.join(e['UNIT_DIR'], UNITS[f])) > held[f]:
            del held[f]
    except OSError:
        del held[f]
if held:
    out['installers'] = held
tmp = '%s.%d.part' % (path, os.getpid())
with open(tmp, 'w', encoding='utf-8') as f:
    json.dump(out, f, indent=1)
    f.write('\n')
os.chmod(tmp, 0o644)
os.replace(tmp, path)
PY
}

# The merge about to be made, written into the status file before it is made
# ("pending": from, to) and taken out by the outcome that settles it. Until
# this, the rollback lived only inside the run that merged: merge, restart,
# up to HEALTH_TIMEOUT + HEALTH_SETTLE (two minutes on the rig) waiting for
# the server, then a reset if it never answered. The rig updates parked with
# the engine running, and the car switched off is its normal shutdown; a key
# turned in that window left the new commit checked out with nothing to say it
# had never been checked, and if it could not serve, every later run skipped
# on "the server did not answer" and nothing ever reset it. A marker that
# cannot be written is no update: without it a power cut is the old blind spot.
#
# With it go what the later run needs to judge as this one would have:
# whether a scanner was running (the health check holds the new code to it),
# the real clock and this boot's id (to tell the process that was up before
# the merge from one started after it; the test clock AUTOUPDATE_NOW is not
# what a server's upMs is measured against, and a Pi has no RTC, so across a
# reboot its clock cannot say which came first but the boot id can), and,
# written again just before a rollback's reset, "rolling": a run cut between
# that reset and its record left HEAD at "from" exactly as a run cut before
# its merge does, and only this tells the commit to refuse from the one never
# tried.
set_pending() {
    [ "$DRY" = 1 ] && return 0
    as_owner mkdir -p "$(dirname "$STATUS_FILE")" 2>/dev/null
    PFROM="$1" PTO="$2" PSCANNER="${3:-0}" PROLLING="${4:-0}" \
    as_owner python3 - "$STATUS_FILE" <<'PY' 2>/dev/null
import json, os, sys, time
path = sys.argv[1]
e = os.environ
try:
    with open(path, encoding='utf-8') as f:
        st = json.load(f)
    if not isinstance(st, dict):
        st = {}
except (OSError, ValueError):
    st = {}
try:
    boot = open('/proc/sys/kernel/random/boot_id').read().strip()
except OSError:
    boot = ''
st['pending'] = {'from': e['PFROM'], 'to': e['PTO'], 'atMs': int(time.time() * 1000),
                 'scanner': e['PSCANNER'] == '1', 'boot': boot}
if e['PROLLING'] == '1':
    st['pending']['rolling'] = True
tmp = '%s.%d.part' % (path, os.getpid())
with open(tmp, 'w', encoding='utf-8') as f:
    json.dump(st, f, indent=1)
    f.write('\n')
os.chmod(tmp, 0o644)
os.replace(tmp, path)
PY
}

# The pending merge as "FROM TO SINCE SCANNER ROLLING", or nothing: an
# unreadable file or a marker that is not two commit names is no marker.
# SINCE is the epoch second an answering process must have started after to
# be one the merge's restart started: the marker's own time on this boot, 0
# (any process) when the machine has booted since, which restarted the server.
pending_of() {
    python3 - "$STATUS_FILE" <<'PY' 2>/dev/null
import json, re, sys
try:
    p = json.load(open(sys.argv[1], encoding='utf-8')).get('pending')
except (OSError, ValueError, AttributeError):
    p = None
if isinstance(p, dict):
    a, b = p.get('from'), p.get('to')
    if all(isinstance(x, str) and re.fullmatch(r'[0-9a-f]{40}([0-9a-f]{24})?', x) for x in (a, b)):
        try:
            boot = open('/proc/sys/kernel/random/boot_id').read().strip()
        except OSError:
            boot = ''
        at = p.get('atMs')
        since = 0
        if isinstance(at, (int, float)) and not isinstance(at, bool) \
                and not (boot and p.get('boot') and p.get('boot') != boot):
            since = int(at // 1000)
        print(a, b, since, 1 if p.get('scanner') is True else 0, 1 if p.get('rolling') is True else 0)
PY
}

# The marker taken out and nothing else changed: the outcome it was waiting
# for can no longer be told (the checkout is not at its commit).
clear_pending() {
    as_owner python3 - "$STATUS_FILE" <<'PY' 2>/dev/null || say "could not write the status file"
import json, os, sys
path = sys.argv[1]
try:
    with open(path, encoding='utf-8') as f:
        st = json.load(f)
except (OSError, ValueError):
    raise SystemExit
if not isinstance(st, dict) or 'pending' not in st:
    raise SystemExit
del st['pending']
tmp = '%s.%d.part' % (path, os.getpid())
with open(tmp, 'w', encoding='utf-8') as f:
    json.dump(st, f, indent=1)
    f.write('\n')
os.chmod(tmp, 0o644)
os.replace(tmp, path)
PY
}

# The lock: one of us at a time, and never beside the nightly report.
# Opened to append, as places_nightly.sh opens it, and never touched: that
# script reads the lock's mtime to tell a wedged run from a running one.
# Made by the owner when it is not there, so a root-made lock cannot shut the
# owner's cron job out of its own file. Taken once a run (a cut-short update
# takes it before the clock's gates, the rest after them); on a refusal it is
# recorded, and LOCK_RC is what main returns.
take_lock() {
    [ "${LOCKED:-0}" = 1 ] && return 0
    [ -e "$LOCK" ] || as_owner touch "$LOCK" 2>/dev/null
    if ! exec 9>> "$LOCK"; then
        record skipped "cannot open the lock ($LOCK)"
        LOCK_RC=1
        return 1
    fi
    if ! flock -n 9; then
        record skipped "the lock is held (an update, a sync or the nightly report is running)"
        LOCK_RC=0
        return 1
    fi
    LOCKED=1
}

# GET a path of the local server, the body on stdout; non-zero when it did
# not answer 2xx inside the time given.
ask() { curl -fsS -m "${2:-10}" "$BASE$1" 2>/dev/null; }

# Is a shift on? The rig's own answers, read the way they are meant to be:
# ages rather than timestamps (statusNow's rule), and the journal's newest
# offer against this machine's own clock, which both came from. Prints
# "busy <why>" or "idle", then "scanner 1|0" (whether a scanner was running,
# which the health check later holds the new code to).
judge() {
    STATUS_JSON="$1" NEWEST_JSON="$2" QUIET_MS="$((QUIET_MIN * 60000))" python3 - <<'PY'
import json, os, time
e = os.environ
quiet = int(e['QUIET_MS'])
try:
    st = json.loads(e['STATUS_JSON'])
except ValueError:
    st = None
if not isinstance(st, dict):
    print('busy its status was not JSON')
    print('scanner 0')
    raise SystemExit
def mins(ms):
    return '%d min ago' % max(0, round(ms / 60000.0))
def num(v):
    return v if isinstance(v, (int, float)) and not isinstance(v, bool) else None
why = None
sc = st.get('scanner') if isinstance(st.get('scanner'), dict) else {}
beat = st.get('beat') if isinstance(st.get('beat'), dict) else {}
gps = beat.get('gps') if isinstance(beat.get('gps'), dict) else {}
fix = gps.get('fix') if isinstance(gps.get('fix'), dict) else {}
if st.get('holding'):
    why = 'an order is held'
elif num(st.get('offerAgeMs')) is not None and st['offerAgeMs'] < quiet:
    why = 'an offer ' + mins(st['offerAgeMs'])
elif num(st.get('lastAgeMs')) is not None and st['lastAgeMs'] < quiet:
    why = 'a reading ' + mins(st['lastAgeMs'])
elif fix.get('driving') is True and (num(beat.get('ageMs')) or 0) < 5 * 60000:
    why = 'the car is moving'
elif num(st.get('upMs')) is not None and st['upMs'] < quiet:
    # The ages above are this process's memory: one up for less than the
    # window cannot say there was no reading in it. A rig booted for a shift
    # with no offer yet would otherwise look quiet.
    why = 'the server has been up only ' + mins(st['upMs']).replace(' ago', '') \
        + ', too short to vouch for the quiet window'
else:
    # The journal's newest offer: what offerAgeMs cannot say across a
    # restart of the server, which forgets it.
    try:
        nw = json.loads(e.get('NEWEST_JSON') or 'null')
    except ValueError:
        nw = None
    if isinstance(nw, dict) and num(nw.get('newest')):
        age = time.time() * 1000 - nw['newest']
        if -5 * 60000 < age < quiet:
            why = 'an offer in the journal ' + mins(age)
print('busy ' + why if why else 'idle')
print('scanner %d' % (1 if sc.get('enabled') and sc.get('running') else 0))
PY
}

# One look at the server after a restart: "ok", or why not. SINCE is when the
# restart was asked for (epoch seconds); MIN_UP the seconds the process must
# have been up (the settle's "it did not fall over meanwhile"). FELL_BEFORE,
# when given, is the scanner's fall count at an earlier look of the same
# process: a pending merge's later check (recover_pending) finds a process
# that may have been up an hour of a shift, whose lifetime count can hold a
# hiccup the camera came back from, so there the scanner is held to not
# falling again during the settle rather than to never having fallen.
look() {
    local body
    body="$(ask /api/status 5)" || { echo "no answer"; return; }
    BODY="$body" SINCE="$1" MIN_UP="$2" WANT_SCANNER="$3" FELL_BEFORE="${4:-}" python3 - <<'PY'
import json, os, time
e = os.environ
try:
    st = json.loads(e['BODY'])
except ValueError:
    st = None
if not isinstance(st, dict):
    print('an answer that was not its status')
    raise SystemExit
up = st.get('upMs')
if isinstance(up, (int, float)):
    # The process answering must be one started by the restart: an old one
    # still answering while a slow manager gets round to it is not the new
    # code saying it is healthy.
    if up / 1000.0 > time.time() - float(e['SINCE']) + 5:
        print('the old process still answering')
        raise SystemExit
    if up / 1000.0 < float(e['MIN_UP']) - 1:
        print('the server restarted itself during the check')
        raise SystemExit
if e['WANT_SCANNER'] == '1':
    sc = st.get('scanner') if isinstance(st.get('scanner'), dict) else {}
    fell = sc.get('fell') if isinstance(sc.get('fell'), (int, float)) else 0
    if e['FELL_BEFORE'] != '':
        # '-': the first count could not be read; only "running" is asked.
        before = fell if e['FELL_BEFORE'] == '-' else int(e['FELL_BEFORE'])
        if fell > before or not sc.get('running'):
            print('its scanner is falling over (%s since the first look, running: %s)'
                  % (max(0, fell - before), 'yes' if sc.get('running') else 'no'))
            raise SystemExit
    elif fell > 0 or not sc.get('running'):
        print('the scanner fell over after the restart')
        raise SystemExit
print('ok')
PY
}

# The scanner's lifetime fall count as the server says it now (0 when it does
# not say, '-' when it did not answer: a slow answer on a busy Pi is no reason
# to count every old fall against the new code): the FELL_BEFORE of a later
# look.
fell_now() {
    local body
    body="$(ask /api/status 5)" || { echo -; return; }
    BODY="$body" python3 -c 'import json, os
try:
    f = json.loads(os.environ["BODY"]).get("scanner", {}).get("fell")
except (ValueError, AttributeError):
    f = None
print(int(f) if isinstance(f, (int, float)) and not isinstance(f, bool) else 0)' 2>/dev/null || echo -
}

# Healthy after a restart: answers as a new process within HEALTH_TIMEOUT,
# and after HEALTH_SETTLE more seconds is the same process, with its scanner
# up if one was up before. Prints why not, on failure.
healthy() {
    local since="$1" want_scanner="$2" deadline said
    deadline=$(( $(date +%s) + HEALTH_TIMEOUT ))
    while :; do
        said="$(look "$since" 0 0)"
        [ "$said" = ok ] && break
        if [ "$(date +%s)" -ge "$deadline" ]; then
            echo "$said after ${HEALTH_TIMEOUT}s"
            return 1
        fi
        sleep 2
    done
    if [ "$HEALTH_SETTLE" -gt 0 ] || [ "$want_scanner" = 1 ]; then
        sleep "$HEALTH_SETTLE"
        said="$(look "$since" "$HEALTH_SETTLE" "$want_scanner")"
        if [ "$said" != ok ]; then
            echo "$said"
            return 1
        fi
    fi
    also_up
}

# Does a process started after SINCE answer its status within HEALTH_TIMEOUT?
# No restart came first, so an old process answering is not waited out: it
# will not turn into the new code by itself. Prints why not, on failure.
answers_within() {
    local since="$1" deadline said
    deadline=$(( $(date +%s) + HEALTH_TIMEOUT ))
    while :; do
        said="$(look "$since" 0 0)"
        [ "$said" = ok ] && return 0
        case "$said" in "the old process"*) echo "$said"; return 1 ;; esac
        if [ "$(date +%s)" -ge "$deadline" ]; then
            echo "$said after ${HEALTH_TIMEOUT}s"
            return 1
        fi
        sleep 2
    done
}

# A merge left pending by a run that never reached its outcome (set_pending):
# finished now, the way that run would have finished it. Sets RECOVERED=1 when
# main is to stop with this function's status; otherwise main carries on.
#
# It is asked before the clock's gates and the boot's, because the case it is
# for is a rig that boots for a shift on code that cannot serve: waiting for
# 22:00 or for half an hour of uptime is the shift lost. That does not break
# "never during a shift": it restarts nothing that is working. The check is
# the health check's own, less the restart it follows: an answer from a
# process started after the merge, then HEALTH_SETTLE later the same process
# (uberscan.service restarts a crashed server forever, so one that listens and
# dies a few seconds later answers now and then, and only "it restarted
# itself" catches it), with its scanner not falling over if one ran before
# the merge (the server starts it at boot from the new code, so it is there to
# be watched). A first version asked only for one answer and kept both of
# those broken commits for good. The rollback it makes is of a server that
# keeps dying or a scanner that keeps dying: no card is being read either way.
# An old process still answering (a run killed after its merge, the machine
# not rebooted) is the new code not started yet: left pending, not judged.
recover_pending() {
    local pend pfrom pto psince pscanner prolling at on said since after fell0
    RECOVERED=0
    pend="$(pending_of)"
    [ -n "$pend" ] || return 0
    read -r pfrom pto psince pscanner prolling <<< "$pend"
    if ! take_lock; then RECOVERED=1; return "$LOCK_RC"; fi
    at="$(g rev-parse HEAD 2>/dev/null)"
    if [ "$prolling" = 1 ] && [ "$at" = "$pfrom" ] \
            && g merge-base --is-ancestor "$pfrom" "$pto" 2>/dev/null; then
        # A rollback cut short after its reset: the checkout is back where it
        # was, and what is missing is the record that refuses the commit, without
        # which the next eligible run merged it again for another round of
        # restart and rollback. The server is not restarted here: after a power
        # cut the boot started it from this checkout.
        RECOVERED=1
        record "rolled back" "an update's rollback was cut short after its reset (the power?); finished on a later run" "$pfrom" "$pto" "" "$pto"
        return 3
    fi
    if [ "$at" != "$pto" ] || ! g merge-base --is-ancestor "$pfrom" "$pto" 2>/dev/null; then
        # Cut before the merge or moved by hand since: whichever, the checkout
        # is not the commit that was waiting, and nothing here is ours to undo.
        say "an update left pending ($(short "$pfrom") -> $(short "$pto")) is not what is checked out (${at:+$(short "$at")}): forgotten, nothing touched"
        [ "$DRY" = 1 ] || clear_pending
        return 0
    fi
    RECOVERED=1
    if said="$(answers_within "$psince")"; then
        said=ok
        if [ "$HEALTH_SETTLE" -gt 0 ] || [ "$pscanner" = 1 ]; then
            fell0="$(fell_now)"
            sleep "$HEALTH_SETTLE"
            said="$(look "$psince" "$HEALTH_SETTLE" "$pscanner" "$fell0")"
        fi
        if [ "$said" = ok ]; then
            COUNT="$(g rev-list --count "$pfrom..$pto" 2>/dev/null)"
            record updated "" "$pfrom" "$pto" "the run that took it was cut short before its health check (the power?); it passed it on a later run"
            return 0
        fi
    elif [[ "$said" == "the old process"* ]]; then
        record skipped "$(short "$pto") is checked out but not yet started (the server answering is older than the update, cut short before its restart); left pending for the next restart or boot" "$pfrom" "$pto"
        return 0
    fi
    on="$(g symbolic-ref --quiet --short HEAD 2>/dev/null)"
    if [ "$on" != "$BRANCH" ] || [ -n "$(g status --porcelain --untracked-files=no 2>/dev/null)" ]; then
        record skipped "the server is not healthy at $(short "$pto") ($said), an update cut short before its health check, but the checkout is not as that update left it (nothing touched)" "$pfrom" "$pto"
        return 0
    fi
    if [ "$DRY" = 1 ]; then
        say "would roll back $(short "$pto") -> $(short "$pfrom"), an update cut short whose server is not healthy ($said); nothing changed (--dry-run)"
        return 0
    fi
    # --- the rollback the cut-short run would have made: to the exact commit.
    set_pending "$pfrom" "$pto" "$pscanner" 1 || true
    g reset --quiet --hard "$pfrom"
    since="$(date +%s)"
    if ! restart > /dev/null 2>&1; then
        after="; the restart after the rollback failed too"
    elif ! after="$(healthy "$since" 0)"; then
        after="; and after the rollback: $after"
    else
        after=""
    fi
    record "rolled back" "an update cut short before its health check, and its server was not healthy ($said)$after" "$pfrom" "$pto" "" "$pto"
    return 3
}

restart() {
    ALSO_FAILED=""
    if [ -n "$RESTART_CMD" ]; then
        bash -c "$RESTART_CMD" 9>&- || return
    else
        "$SYSTEMCTL" restart uberscan.service 9>&- || return
        # The lite kiosk (lite/install.sh, KIOSK=cage) holds a browser on the
        # card; restarted with the server so it opens on the new page.
        if "$SYSTEMCTL" is-enabled --quiet uberscan-kiosk.service 2>/dev/null; then
            "$SYSTEMCTL" restart uberscan-kiosk.service 9>&- || true
        fi
    fi
    restart_also
}

# THE OTHER PROGRAMS ON THIS CHECKOUT (the owner, Dec 2026: "make the nightly
# update restart streets too so it is all managed automatically"). The
# NucBox's streets relay is the same server.js on 8081, run by its own unit,
# and an update restarted only the manager's Uber Scan: streets kept the code
# it booted with, 13 days of it on the night that was found. Each unit is
# restarted after the server, and again after a rollback, so both always run
# the same commit. A unit that will not restart fails the update like the
# server's own restart does: rolled back, said in the status.
restart_also() {
    local u
    for u in $ALSO_RESTART; do
        if [ "$(id -u)" = 0 ]; then
            "$SYSTEMCTL" restart "$u" 9>&- < /dev/null && continue
        else
            sudo -n "$SYSTEMCTL" restart "$u" 9>&- < /dev/null && continue
        fi
        ALSO_FAILED="${ALSO_FAILED:+$ALSO_FAILED, }$u"
    done
    [ -z "$ALSO_FAILED" ]
}

# Each ALSO_RESTART unit active within HEALTH_TIMEOUT and, ALSO_SETTLE seconds
# later, still active as the same process: a unit with Restart= that dies on
# the new code is "active" between its crashes, and only its MainPID moving
# says so. Prints why not, on failure.
also_up() {
    local u deadline pid
    for u in $ALSO_RESTART; do
        deadline=$(( $(date +%s) + HEALTH_TIMEOUT ))
        until "$SYSTEMCTL" is-active --quiet "$u" 2>/dev/null; do
            if [ "$(date +%s)" -ge "$deadline" ]; then
                echo "$u not active ${HEALTH_TIMEOUT}s after the restart"
                return 1
            fi
            sleep 2
        done
        pid="$("$SYSTEMCTL" show -p MainPID --value "$u" 2>/dev/null)"
        sleep "$ALSO_SETTLE"
        if ! "$SYSTEMCTL" is-active --quiet "$u" 2>/dev/null \
                || [ "$("$SYSTEMCTL" show -p MainPID --value "$u" 2>/dev/null)" != "$pid" ]; then
            echo "$u did not stay up after the restart"
            return 1
        fi
    done
    return 0
}

# A change the merge would bring that an update must not take by itself:
# packages to install. Prints the reason, or nothing.
needs_hands() {
    local from="$1" to="$2" files f
    files="$(g diff --name-only "$from" "$to")"
    while IFS= read -r f; do
        case "$f" in
            requirements*.txt|*/requirements*.txt|pyproject.toml|*/pyproject.toml|Pipfile|Pipfile.lock|setup.py|setup.cfg|package-lock.json|npm-shrinkwrap.json)
                echo "requirements changed ($f)"; return ;;
        esac
    done <<< "$files"
    # package.json carries no dependencies today (the server is zero-install);
    # the day it does, they are an `npm install`, which is a person's.
    if grep -qx 'package.json' <<< "$files"; then
        if [ "$(deps_of "$from" package.json)" != "$(deps_of "$to" package.json)" ]; then
            echo "requirements changed (package.json's dependencies)"; return
        fi
    fi
    # lite/install.sh's package list is the rig's requirements file in all but
    # name (lite/README.md: re-running it after a pull is how a lite rig
    # updates): a package added there is one the new code may need.
    if [ "$ROLE" = rig ] && grep -qx 'lite/install.sh' <<< "$files"; then
        if [ "$(pkgs_of "$from")" != "$(pkgs_of "$to")" ]; then
            echo "requirements changed (lite/install.sh's packages)"; return
        fi
    fi
}

deps_of() {
    g show "$1:$2" 2>/dev/null | python3 -c '
import json, sys
try:
    p = json.load(sys.stdin)
except ValueError:
    p = {}
print(json.dumps({k: p.get(k) for k in ("dependencies", "optionalDependencies", "peerDependencies")}, sort_keys=True))
' 2>/dev/null
}

pkgs_of() {
    g show "$1:lite/install.sh" 2>/dev/null \
        | grep -E 'pkgs(\+)?=|^[[:space:]]+python3-|apt-get install|pip3? install' || true
}

uptime_min() {
    local up
    up="$(cut -d. -f1 /proc/uptime 2>/dev/null)"
    echo $(( $(num "$up" 999999) / 60 ))
}

# Is HOUR (0-23) inside SPEC ("22-10,14-16": hours and inclusive ranges, a
# range may wrap midnight)? Prints yes, no, or bad for a spec it cannot read,
# which the caller takes as a skip: a gate nobody can read is not open.
in_hours() {
    local spec="$1" h="$2" part a b found=no
    local -a parts
    IFS=, read -r -a parts <<< "$spec"
    [ "${#parts[@]}" -gt 0 ] || { echo bad; return; }
    for part in "${parts[@]}"; do
        part="${part// /}"
        case "$part" in
            *-*) a="${part%-*}"; b="${part#*-}" ;;
            *) a="$part"; b="$part" ;;
        esac
        case "$a$b" in ''|*[!0-9]*) echo bad; return ;; esac
        a=$((10#$a)); b=$((10#$b))
        if [ "$a" -gt 23 ] || [ "$b" -gt 23 ]; then echo bad; return; fi
        if [ "$a" -le "$b" ]; then
            [ "$h" -ge "$a" ] && [ "$h" -le "$b" ] && found=yes
        else
            { [ "$h" -ge "$a" ] || [ "$h" -le "$b" ]; } && found=yes
        fi
    done
    echo "$found"
}

# The time of the last update when it was in the current driver day, or
# nothing. The day turns at 4am by the clock, as advice.js dayKeyOf turns it
# (clock time, not four hours of real time, so a clock change does not move
# the boundary): 03:50 belongs to the day before.
updated_today() {
    NOW_S="$NOW" python3 - "$STATUS_FILE" <<'PY' 2>/dev/null
import datetime, json, os, sys
try:
    lu = json.load(open(sys.argv[1], encoding='utf-8')).get('lastUpdate') or {}
except (OSError, ValueError, AttributeError):
    lu = {}
at = lu.get('atMs') if isinstance(lu, dict) else None
if isinstance(at, (int, float)) and not isinstance(at, bool):
    def day(t):
        d = datetime.datetime.fromtimestamp(t)
        return d.date() - datetime.timedelta(days=1) if d.hour < 4 else d.date()
    if day(at / 1000.0) == day(float(os.environ['NOW_S'])):
        print(datetime.datetime.fromtimestamp(at / 1000.0).strftime('%H:%M'))
PY
}

show_status() {
    local file="${STATUS_FILE}"
    if [ ! -f "$file" ]; then
        echo "no update has run yet ($file is not there)"
        return 0
    fi
    python3 - "$file" <<'PY'
import json, sys
s = json.load(open(sys.argv[1], encoding='utf-8'))
print('%s  %s' % (s.get('at'), s.get('words') or s.get('outcome')))
if s.get('note'):
    print('note: ' + s['note'])
held = s.get('installers')
if isinstance(held, dict) and held:
    print('re-run by hand (changed by an update, its unit not rewritten since): ' + ', '.join(sorted(held)))
if s.get('refused'):
    print('refused (rolled back): %s, %s' % (s['refused'][:7], s.get('refusedAt')))
lu = s.get('lastUpdate')
if isinstance(lu, dict):
    print('last updated %s: %s -> %s' % (lu.get('at'), (lu.get('from') or '')[:7], (lu.get('to') or '')[:7]))
PY
}

main() {
    DRY=0
    case "${1:-}" in
        --dry-run) DRY=1 ;;
        --status) settings; show_status; return ;;
        -h|--help) sed -n '2,12p' "$0"; return 0 ;;
        '') ;;
        *) echo "usage: bash tools/autoupdate.sh [--dry-run|--status]" >&2; return 2 ;;
    esac
    settings

    if [ "$ENABLED" != 1 ]; then
        record skipped "turned off (ENABLED=$ENABLED)"
        return 0
    fi
    local tool
    for tool in curl python3 flock timeout git; do
        if ! command -v "$tool" >/dev/null 2>&1; then
            record skipped "no $tool on this machine"
            return 1
        fi
    done

    # --- a merge an earlier run made and never saw answer (recover_pending).
    local rc
    recover_pending; rc=$?
    [ "$RECOVERED" = 1 ] && return "$rc"

    # --- the clock's two gates, the rig's hourly runs. Said in the journal
    # only: the status file keeps what last happened.
    if [ -n "$UPDATE_HOURS" ]; then
        local hour
        hour="$(date -d "@$NOW" +%H)"
        case "$(in_hours "$UPDATE_HOURS" "$((10#$hour))")" in
            yes) ;;
            no) say "skipped: $hour:00 is outside UPDATE_HOURS ($UPDATE_HOURS)"; return 0 ;;
            *) record skipped "UPDATE_HOURS is not understood ('$UPDATE_HOURS'): hours 0-23, ranges like 22-10, commas between"
               return 0 ;;
        esac
    fi
    if [ "$DAILY_CAP" = 1 ]; then
        local today
        today="$(updated_today)"
        if [ -n "$today" ]; then
            say "skipped: already updated this driver day (at $today); the next after the 4am turn"
            return 0
        fi
    fi

    # --- the lock (take_lock).
    take_lock || return "$LOCK_RC"

    if [ "$ROLE" = rig ]; then
        if [ -n "$SYNC_UNIT" ] \
           && [ "$("$SYSTEMCTL" show -p ActiveState --value "$SYNC_UNIT" 2>/dev/null)" = activating ]; then
            record skipped "a sync is running"
            return 0
        fi
        local up
        up="$(uptime_min)"
        if [ "$up" -lt "$BOOT_QUIET_MIN" ]; then
            record skipped "booted $up min ago (a shift starting, not ending)"
            return 0
        fi
    fi

    # --- the checkout: on BRANCH, with nothing of anybody's in it.
    if ! g rev-parse --git-dir >/dev/null 2>&1; then
        record skipped "$REPO is not a git checkout"
        return 1
    fi
    local on from to count
    on="$(g symbolic-ref --quiet --short HEAD 2>/dev/null)"
    if [ "$on" != "$BRANCH" ]; then
        record skipped "the checkout is on ${on:-a detached HEAD}, not $BRANCH (check it out once by hand, or set BRANCH)"
        return 0
    fi
    # Tracked changes, staged or not. Untracked files are not counted: the
    # rig writes its own (all gitignored), and an untracked file the merge
    # would overwrite makes git refuse the fast-forward, which is said below.
    if [ -n "$(g status --porcelain --untracked-files=no 2>/dev/null)" ] \
       || ! g diff --quiet HEAD -- 2>/dev/null; then
        record skipped "local changes in the checkout (nothing touched; commit or undo them by hand)"
        return 0
    fi

    # --- a shift? Asked of the server itself. Unanswered on the rig is the
    # cautious side: a rig whose server is down at 4am is in no state to be
    # updated, and a server that cannot say "no shift" has not said it.
    local status newest verdict scanner_was
    if ! status="$(ask /api/status 10)"; then
        record skipped "the server on port $PORT did not answer"
        return 0
    fi
    scanner_was=0
    if [ "$ROLE" = rig ]; then
        newest="$(ask /api/journal/newest 30 || true)"
        verdict="$(judge "$status" "$newest")"
        case "$verdict" in
            busy*) record skipped "a shift: $(sed -n '1s/^busy //p' <<< "$verdict")"; return 0 ;;
            # Only a plain "idle" is no shift. A judge that could not run
            # (no python3, say) said nothing, and silence is not an answer.
            idle*) ;;
            *) record skipped "could not tell whether a shift is on"; return 0 ;;
        esac
        grep -qx 'scanner 1' <<< "$verdict" && scanner_was=1
    fi

    # --- what is new on BRANCH. Only that branch is fetched.
    if ! fetch_branch; then
        record skipped "could not fetch $BRANCH from $REMOTE ($FETCH_FAILED)"
        return 0
    fi
    from="$(g rev-parse HEAD)"
    to="$(g rev-parse --verify --quiet "refs/remotes/$REMOTE/$BRANCH")"
    if [ -z "$to" ]; then
        record skipped "no $REMOTE/$BRANCH after the fetch" "$from"
        return 0
    fi
    if [ "$from" = "$to" ]; then
        record current "" "$from"
        return 0
    fi
    if ! g merge-base --is-ancestor "$from" "$to"; then
        if g merge-base --is-ancestor "$to" "$from"; then
            record skipped "the checkout is ahead of $REMOTE/$BRANCH: nothing to take" "$from" "$to"
        else
            record skipped "$BRANCH has diverged from $REMOTE/$BRANCH: cannot fast-forward" "$from" "$to"
        fi
        return 0
    fi
    local refused
    refused="$(python3 -c 'import json,sys
try: print(json.load(open(sys.argv[1])).get("refused") or "")
except Exception: print("")' "$STATUS_FILE" 2>/dev/null)"
    if [ -n "$refused" ] && [ "$refused" = "$to" ]; then
        record skipped "$(short "$to") was rolled back before; waiting for a newer commit" "$from" "$to"
        return 0
    fi
    local hands
    hands="$(needs_hands "$from" "$to")"
    if [ -n "$hands" ]; then
        record skipped "needs a manual update: $hands" "$from" "$to"
        return 0
    fi
    if [ "$VERIFY_SIGNED" = 1 ] && ! g verify-commit "$to" >/dev/null 2>&1; then
        record skipped "$(short "$to") is not signed by a key this account trusts (VERIFY_SIGNED=1)" "$from" "$to"
        return 0
    fi
    # --- a shift, asked again. The first look came before a fetch that may
    # take FETCH_TIMEOUT (two minutes over a weak link): a driver who went
    # online in it would have the server and scanner restarted under the
    # shift's first card, the verdict lost and HEALTH_SETTLE on top. So the
    # same question, the same judge, just before the merge; anything but a
    # plain "idle" is still no.
    if [ "$ROLE" = rig ]; then
        if ! status="$(ask /api/status 10)"; then
            record skipped "the server on port $PORT stopped answering during the fetch" "$from" "$to"
            return 0
        fi
        newest="$(ask /api/journal/newest 30 || true)"
        verdict="$(judge "$status" "$newest")"
        case "$verdict" in
            idle*) ;;
            busy*) record skipped "a shift began during the fetch: $(sed -n '1s/^busy //p' <<< "$verdict")" "$from" "$to"
                   return 0 ;;
            *) record skipped "could not tell whether a shift began during the fetch" "$from" "$to"
               return 0 ;;
        esac
        scanner_was=0
        grep -qx 'scanner 1' <<< "$verdict" && scanner_was=1
    fi
    count="$(g rev-list --count "$from..$to")"
    COUNT="$count"
    if [ "$DRY" = 1 ]; then
        say "would update $(short "$from") -> $(short "$to") ($count commit(s)) and restart; nothing changed (--dry-run)"
        return 0
    fi

    # A note, not a skip: the units the installers write are not rewritten by
    # a pull, and a changed installer is the owner's to re-run when convenient.
    local note="" changed
    INSTALLERS=""
    changed="$(g diff --name-only "$from" "$to")"
    for f in rpi/install-service.sh lite/install.sh tools/install-sync.sh tools/install-autoupdate.sh tools/food-refresh.sh; do
        if grep -qx "$f" <<< "$changed"; then
            note="${note:+$note, }$f changed (re-run it by hand to rewrite its unit)"
            INSTALLERS="${INSTALLERS:+$INSTALLERS }$f"
        fi
    done

    # --- the update itself.
    local said
    if ! set_pending "$from" "$to" "${scanner_was:-0}"; then
        record skipped "could not mark the update pending in $STATUS_FILE (nothing would roll it back after a power cut)" "$from" "$to"
        return 0
    fi
    if ! said="$(g merge --ff-only --quiet "$to" 2>&1)"; then
        # A refused fast-forward moves nothing (git checks before it writes),
        # so there is nothing of ours to undo, and nothing else is ours to.
        record skipped "the fast-forward was refused: $(head -n 1 <<< "$said")" "$from" "$to" "" "" 1
        return 0
    fi
    local since why
    since="$(date +%s)"
    if ! restart > /dev/null 2>&1; then
        why="${ALSO_FAILED:+could not restart $ALSO_FAILED}"
        why="${why:-the restart command failed}"
    elif ! why="$(healthy "$since" "$scanner_was")"; then
        :
    else
        record updated "" "$from" "$to" "$note"
        return 0
    fi

    # --- the rollback: its own merge and nothing else, to the exact commit.
    # Marked first (set_pending's "rolling"), so a cut before the record still
    # refuses the commit; a marker that will not write does not stop it.
    set_pending "$from" "$to" "${scanner_was:-0}" 1 || true
    g reset --quiet --hard "$from"
    since="$(date +%s)"
    local after=""
    if ! restart > /dev/null 2>&1; then
        after="; the restart after the rollback failed too"
    elif ! after="$(healthy "$since" 0)"; then
        after="; and after the rollback: $after"
    else
        after=""
    fi
    record "rolled back" "$why$after" "$from" "$to" "$note" "$to"
    return 3
}

# BRANCH alone, under FETCH_TIMEOUT, saying why it failed in FETCH_FAILED.
fetch_branch() {
    local rc
    as_owner env GIT_TERMINAL_PROMPT=0 GIT_ASKPASS=/bin/false SSH_ASKPASS=/bin/false \
        timeout "$FETCH_TIMEOUT" git -C "$REPO" fetch --quiet --no-tags "$REMOTE" \
        "+refs/heads/$BRANCH:refs/remotes/$REMOTE/$BRANCH" >/dev/null 2>&1 < /dev/null
    rc=$?
    case "$rc" in
        0) return 0 ;;
        124) FETCH_FAILED="no answer in ${FETCH_TIMEOUT}s" ;;
        *) FETCH_FAILED="git said no: the network, the credentials, or no such branch" ;;
    esac
    return 1
}

# All of the above is read before any of it runs, and nothing after this line
# is: the merge rewrites this very file, and bash reads a script as it goes.
main "$@"; exit $?
