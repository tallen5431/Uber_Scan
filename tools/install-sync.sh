#!/usr/bin/env bash
# Install the timer that copies this rig's offers to a machine outside the car.
#
#   bash tools/install-sync.sh http://nuc.lan:8080
#
# Everything the unit needs is discovered rather than assumed. The first version
# of this shipped units with `User=pi` and `/home/pi/Uber_Scan` written into
# them, which is the default on a fresh Raspberry Pi OS image and is wrong the
# moment anybody names their account something else — and it fails at
# `systemctl enable` time with a message about a unit file, which does not point
# at the actual problem.
set -eu

usage() {
    cat <<'EOF'
usage: bash tools/install-sync.sh <url-of-the-machine-keeping-the-copy> [token]

  bash tools/install-sync.sh http://nuc.lan:8080
  bash tools/install-sync.sh https://nuc.example.net secret-token

Use the address that works from the *road*, not just the driveway. A Tailscale
or WireGuard name syncs from anywhere the rig has a signal; a 192.168.x.x
address only syncs when it is parked at home, which is the one time the data
was never really at risk.
EOF
}

if [ "$#" -lt 1 ] || [ "${1:-}" = "-h" ] || [ "${1:-}" = "--help" ]; then
    usage
    exit 1
fi

SYNC_TO="$1"
SYNC_TOKEN="${2:-}"

REPO="$(cd "$(dirname "$0")/.." && pwd)"
# The account that owns the checkout, not whoever ran sudo. Getting this wrong
# gives a timer that runs as root and writes root-owned files into a home
# directory, which then breaks the scanner rather than the sync.
RUN_AS="$(stat -c '%U' "$REPO")"
PYTHON="$(command -v python3 || true)"

if [ -z "$PYTHON" ]; then
    echo "no python3 on PATH — the sync needs it" >&2
    exit 1
fi
if [ ! -f "$REPO/rpi/sync.py" ]; then
    echo "$REPO does not look like the Uber Scan checkout (no rpi/sync.py)." >&2
    echo "Run this from inside the repository, and 'git pull' first if it is old." >&2
    exit 1
fi

echo "repository : $REPO"
echo "running as : $RUN_AS"
echo "python     : $PYTHON"
echo "sending to : $SYNC_TO"
echo

# Check the destination answers at all, before anything else.
#
# The "try it once" run below cannot do this on its own, and that is deliberate
# on sync.py's side rather than a bug: a car is out of range most of the time,
# so a failure to connect is normal and exits 0. Which means this gate — whose
# whole purpose is "do not install a timer that has never worked" — passed
# happily on an address nothing was listening on, and the driver got a timer
# quietly syncing to nowhere. Ask the question sync.py refuses to fail on, using
# sync's own far_end so the check that a router login page is not the far end
# stays in one place.
echo "checking $SYNC_TO answers..."
if ! sudo -u "$RUN_AS" "$PYTHON" -c "
import sys
sys.path.insert(0, '$REPO/rpi')
import sync
sys.exit(0 if isinstance(sync.far_end('$SYNC_TO'), dict) else 1)
"; then
    cat >&2 <<EOF

Nothing answered at $SYNC_TO, so the timer is not being installed.

The machine keeping the copy runs the same server as this one, with SCANNER=0
so it does not try to open a camera it has not got. It listens on 8080 unless
PORT says otherwise — 8081 is this Pi's aiming preview, which is a different
thing and cannot receive a journal.

  on the copy machine:  sudo COPY=/var/lib/uberscan/journal.jsonl \\
                             bash rpi/install-service.sh
  then from here:       curl $SYNC_TO/api/journal/newest

That installs it as a service, so the backup survives the machine rebooting.
It used to say \`SCANNER=0 npm start\` here, which is a terminal somebody has to
keep open — and it left out JOURNAL, so the only copy landed inside the clone,
next to a \`git clean\`. To try it by hand first, both are needed:

  SCANNER=0 JOURNAL=/var/lib/uberscan/journal.jsonl npm start
EOF
    exit 1
fi

# ...and then that a real send gets through: the far end may answer and still
# refuse, for reasons worth naming separately below.
echo "trying it once..."
if ! sudo -u "$RUN_AS" "$PYTHON" "$REPO/rpi/sync.py" --to "$SYNC_TO" \
        ${SYNC_TOKEN:+--token "$SYNC_TOKEN"}; then
    echo
    cat >&2 <<EOF
That did not work, so the timer is not being installed — a timer whose job has
never succeeded once is a timer that fails quietly. Fix the above first.

  could not create ...    JOURNAL there points somewhere that account cannot
                          write. Either give it the directory, or point JOURNAL
                          inside its home, where it will make it itself
  older build             it has its own checkout: git pull and restart it there
EOF
    exit 1
fi
echo

# Built here rather than inside the heredoc with ${SYNC_TOKEN:+...}, because
# bash performs QUOTE REMOVAL inside that expansion: the quotes are gone by
# the time the line reaches the file, which is the whole thing being fixed.
# The SYNC_TO line above has no expansion wrapped round it and keeps its own.
TOKEN_LINE=""
if [ -n "$SYNC_TOKEN" ]; then
    TOKEN_LINE="Environment=\"SYNC_TOKEN=${SYNC_TOKEN//%/%%}\""
fi

UNIT=/etc/systemd/system/uberscan-sync.service
TIMER=/etc/systemd/system/uberscan-sync.timer

sudo tee "$UNIT" >/dev/null <<EOF
# Written by tools/install-sync.sh. Re-run that rather than editing this.
[Unit]
Description=Copy this rig's offers to the machine that keeps them
# No network dependency on purpose: being out of range is the normal state in a
# car, and sync.py treats it as such — it says so and exits 0.
After=network.target

[Service]
Type=oneshot
User=$RUN_AS
WorkingDirectory=$REPO
# Quoted, and the % doubled, because systemd reads Environment= as a
# space-separated list of assignments and expands %-specifiers inside it even
# when quoted. rpi/install-service.sh carries the same note over SCANNER_ARGS
# and this file did not, which is the same fault twice.
#
# systemd's own verifier on the unit this used to write:
#   token 'a b'    -> Invalid environment assignment, ignoring: b
#   token 'pc%25'  -> Failed to resolve specifiers in SYNC_TOKEN=..., ignoring
# Both drop the token INTO A LOG NOBODY READS and leave the unit looking
# installed. The far end then answers 403 to every run, so a passphrase with a
# space in it — which the installer had just tested successfully by hand —
# silently ends the backup.
Environment="SYNC_TO=$SYNC_TO"
$TOKEN_LINE
# Sends the offers and, alongside them, the 400-byte calibration, and brings
# back what was done on the copy — ticks, hides, offers typed there — through
# this rig's own server, which it expects at http://127.0.0.1:8080. If the
# server here was moved off 8080, add: Environment=SYNC_LOCAL=http://127.0.0.1:PORT
# Add --no-config if you would rather the calibration stayed in the car, and
# --no-pull for the old one-way behaviour.
# The checkout's path quoted, here and in ReadWritePaths=: systemd splits both
# at spaces, so a checkout under "Uber Scan" ran python on ".../Uber" and
# ignored the write path ("path is not absolute, ignoring: Scan/rpi", in
# systemd-analyze verify's words), and the timer failed every run with the
# unit looking installed. WorkingDirectory= takes the rest of its line whole.
ExecStart=$PYTHON "$REPO/rpi/sync.py" --quiet
# Out of the scanner's way, as the update unit is: this runs every ten minutes
# through a shift, and on a rolled card it was parsing every journal file at
# full priority beside the reader's OCR, whose paired reads are timed in
# hundreds of milliseconds. A backup that finishes a few seconds later loses
# nothing; a card read late is the delay this project exists to remove.
Nice=10
IOSchedulingClass=idle

# It reads the journal and writes only beside it, in rpi/: the `.synced` stamp
# doctor.py reads, and the archives' `.tally`, so a rolled file is counted once.
PrivateTmp=yes
NoNewPrivileges=yes
ProtectSystem=strict
ProtectHome=read-only
ReadWritePaths="$REPO/rpi"

[Install]
WantedBy=multi-user.target
EOF

sudo tee "$TIMER" >/dev/null <<'EOF'
# Written by tools/install-sync.sh. Re-run that rather than editing this.
[Unit]
Description=Copy this rig's offers to the machine that keeps them, regularly

[Timer]
# The interval is not a throughput decision — the busiest day of the measured
# week wrote 2.3MB, which would go in one 4MB POST (5.7MB a week: see
# rpi/journal.py's WEEK_BYTES) — it is how long the newest offer can be missing
# from the copy if the card dies at the worst moment.
#
# OnBootSec is also the catch-up: a run missed while the car was parked and the
# Pi powered down happens two minutes into the next boot rather than being
# skipped in silence. That used to be credited to Persistent=true, which
# systemd.timer(5) says "only has an effect on timers configured with
# OnCalendar=" — this one is monotonic, so the line did nothing while its
# comment named it as the protection.
OnBootSec=2min
OnUnitActiveSec=10min
RandomizedDelaySec=60s

[Install]
WantedBy=timers.target
EOF

sudo systemctl daemon-reload
sudo systemctl enable --now uberscan-sync.timer

echo
echo "installed. it will run every ten minutes."
echo
echo "  systemctl list-timers uberscan-sync.timer    # when it next runs"
echo "  systemctl start uberscan-sync.service        # run it now"
echo "  journalctl -u uberscan-sync.service -n 20    # what it said"
