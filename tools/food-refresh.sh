#!/usr/bin/env bash
# The restaurant index, kept fresh on its own (the owner, 19 Dec 2026: new
# restaurants and changed hours reach the map without a step to remember —
# CLAUDE.md, "Hands free"). Once a month on the NucBox: fetch a fresh Georgia
# extract, build food.json from it (tools/food_index.py), and restart the
# service that serves it. Fails safe at every step: a download that is short,
# a file osmium cannot read, or an index with far fewer places than the one
# it would replace leaves the old food.json where it is, says why in the
# status file and the journal, and exits non-zero.
#
#   sudo bash tools/food-refresh.sh install --bbox=W,S,E,N   # the timer
#   sudo bash tools/food-refresh.sh off                      # stop it
#   bash tools/food-refresh.sh run                           # once, now
#   bash tools/food-refresh.sh --status                      # what the last run did
#
# Install options:
#   --bbox=W,S,E,N     the area, as for food_index.py (required; kept in
#                      /etc/uberscan/food-refresh.env, never in the repo)
#   --out PATH         the index served (default ~/food.json of the
#                      checkout's owner)
#   --restart UNIT     the service restarted after (default uberscan-streets;
#                      'none' for none)
#
# Its own copy of the extract (~/food-src), never the router's: OSRM's files
# are built from ~/osrm's, and replacing that under a running router is a
# step for the owner, not a timer. The 3rd of the month at 04:47, after the
# nightly update's 04:20 and long after any shift.
set -euo pipefail

HERE="$(cd "$(dirname "$0")/.." && pwd)"
ENVF=/etc/uberscan/food-refresh.env
URL_DEFAULT=https://download.geofabrik.de/north-america/us/georgia-latest.osm.pbf
# Georgia's extract is a few hundred MB; a tenth of that is a cut download.
MIN_BYTES=50000000
# An index this much smaller than the one it replaces is a broken build,
# not a month of closures.
MIN_KEEP=0.8

owner() { stat -c %U "$HERE"; }
home_of() { getent passwd "$1" | cut -d: -f6; }

if [ "${1:-}" = "--status" ]; then
  st="$(home_of "$(owner)")/.food-refresh.status"
  if [ -f "$st" ]; then cat "$st"; else echo "food-refresh: never run"; fi
  exit 0
fi

if [ "${1:-}" = "off" ]; then
  systemctl disable --now uberscan-food.timer 2>/dev/null || true
  rm -f /etc/systemd/system/uberscan-food.timer /etc/systemd/system/uberscan-food.service
  systemctl daemon-reload
  echo "food-refresh: the monthly rebuild is off (food.json left as it is)."
  exit 0
fi

if [ "${1:-}" = "install" ]; then
  shift
  BBOX="" OUT="" RESTART=uberscan-streets
  for a in "$@"; do
    case "$a" in
      --bbox=*) BBOX="${a#--bbox=}" ;;
      --out=*) OUT="${a#--out=}" ;;
      --restart=*) RESTART="${a#--restart=}" ;;
      *) echo "food-refresh: unknown option $a" >&2; exit 2 ;;
    esac
  done
  if ! [[ "$BBOX" =~ ^-?[0-9.]+,-?[0-9.]+,-?[0-9.]+,-?[0-9.]+$ ]]; then
    echo "food-refresh: --bbox=W,S,E,N is required (the box food.json was built with)" >&2; exit 2
  fi
  U="$(owner)"; H="$(home_of "$U")"
  [ -n "$OUT" ] || OUT="$H/food.json"
  mkdir -p /etc/uberscan
  printf 'FOOD_BBOX=%s\nFOOD_OUT=%s\nFOOD_RESTART=%s\nFOOD_URL=%s\n' \
    "$BBOX" "$OUT" "$RESTART" "$URL_DEFAULT" > "$ENVF"
  cat > /etc/systemd/system/uberscan-food.service <<EOF
[Unit]
Description=Rebuild the restaurant index from a fresh OpenStreetMap extract
After=network-online.target
Wants=network-online.target

[Service]
Type=oneshot
EnvironmentFile=$ENVF
ExecStart=/bin/bash $HERE/tools/food-refresh.sh run
EOF
  cat > /etc/systemd/system/uberscan-food.timer <<EOF
[Unit]
Description=Monthly restaurant index rebuild

[Timer]
OnCalendar=*-*-03 04:47:00
RandomizedDelaySec=10min

[Install]
WantedBy=timers.target
EOF
  systemctl daemon-reload
  systemctl enable --now uberscan-food.timer
  echo "food-refresh: monthly, the 3rd at 04:47. Settings in $ENVF."
  echo "  systemctl list-timers uberscan-food.timer    # when it next runs"
  echo "  sudo systemctl start uberscan-food.service   # run it now"
  echo "  bash tools/food-refresh.sh --status          # what the last run did"
  exit 0
fi

[ "${1:-}" = "run" ] || { sed -n '2,/^set -euo/p' "$0" | sed '$d; s/^# \{0,1\}//'; exit 2; }

# --- the run -----------------------------------------------------------------
if [ -f "$ENVF" ]; then . "$ENVF"; fi
U="$(owner)"; H="$(home_of "$U")"
OUT="${FOOD_OUT:-$H/food.json}"
URL="${FOOD_URL:-$URL_DEFAULT}"
RESTART="${FOOD_RESTART:-uberscan-streets}"
WORK="$H/food-src"
STATUS="$H/.food-refresh.status"
say() {
  local line
  line="$(date '+%Y-%m-%d %H:%M:%S')  $*"
  echo "food-refresh: $*"
  printf '%s\n' "$line" > "$STATUS"
  chown "$U" "$STATUS" 2>/dev/null || true
}
fail() { say "kept the old index: $*"; exit 1; }

[ -n "${FOOD_BBOX:-}" ] || fail "no box set (sudo bash tools/food-refresh.sh install --bbox=W,S,E,N)"
command -v osmium >/dev/null || fail "osmium is not installed (sudo apt install osmium-tool)"
mkdir -p "$WORK"; chown "$U" "$WORK" 2>/dev/null || true
exec 9>"$WORK/.lock"
flock -n 9 || fail "another rebuild is running"

PBF="$WORK/georgia-latest.osm.pbf"
curl -fsSL --retry 3 --max-time 3600 -o "$PBF.part" "$URL" || fail "the download failed ($URL)"
bytes="$(stat -c %s "$PBF.part")"
[ "$bytes" -ge "$MIN_BYTES" ] || fail "the download was $bytes bytes, too short to be the extract"
osmium fileinfo "$PBF.part" >/dev/null 2>&1 || fail "osmium cannot read the download"
mv -f "$PBF.part" "$PBF"

python3 "$HERE/tools/food_index.py" "$PBF" "$OUT.new" "--bbox=$FOOD_BBOX" 2> "$WORK/build.log" \
  || fail "the build failed: $(tail -1 "$WORK/build.log")"
count() { python3 -c 'import json,sys; print(len(json.load(open(sys.argv[1]))["places"]))' "$1" 2>/dev/null || echo 0; }
new="$(count "$OUT.new")"; old=0
[ -f "$OUT" ] && old="$(count "$OUT")"
if [ "$old" -gt 0 ] && ! python3 -c "import sys; sys.exit(0 if $new >= $old * $MIN_KEEP else 1)"; then
  rm -f "$OUT.new"
  fail "the new index has $new places against $old: too few to trust"
fi
chown "$U" "$OUT.new" 2>/dev/null || true
mv -f "$OUT.new" "$OUT"
if [ "$RESTART" != "none" ]; then
  if ! systemctl restart "$RESTART"; then
    say "rebuilt ($new places), but $RESTART did not restart: it serves the old index until it does"
    exit 1
  fi
fi
say "rebuilt: $new places (was $old), $(tail -1 "$WORK/build.log" | sed 's/^kept //; s/;.*//')"
