#!/usr/bin/env bash
# Open the lite card full screen on the attached display, once the server is up.
#
#   bash lite/kiosk.sh                      # what the kiosk entries run
#   URL=http://localhost:8080/ bash lite/kiosk.sh
#
# Started by lite/install.sh's kiosk entry: the desktop's autostart on Raspberry
# Pi OS with a desktop, or `cage` from a systemd unit on Raspberry Pi OS Lite.
# Both run this rather than chromium directly, for one reason each:
#
#   - the browser must not open before the server answers. The kiosk and the
#     service start together at boot, node takes a few seconds on a Pi, and a
#     browser that loaded first shows "This site can't be reached" for good —
#     it does not retry, and there is no keyboard in the car to press F5 with.
#     So the server is asked (/api/lite, which answers in either mode) until it
#     does, for up to WAIT seconds, and the browser is opened either way after
#     that, so a broken server still says so on the glass — but at
#     lite/waiting.html, not at the card's address. Opening the address itself
#     after the wait put that same error page up for good on any boot slower
#     than WAIT (a Zero 2 W's first start, a server in a crash loop), and cage's
#     Restart=always cannot help a browser that has not exited. The waiting
#     page says it is waiting, asks /api/lite every few seconds itself, and
#     goes to the card when the server answers.
#   - the browser's name differs by release: `chromium-browser` on Bookworm,
#     `chromium` after it. Found here, once, rather than in two kiosk entries.
#
# Its own profile, in the runtime directory (gone at every boot): with the
# driver's ordinary Chromium already open on the same profile, a second launch
# only hands its address to that browser, which opens an ordinary window and
# ignores --kiosk — the full panel's case (rpi/install-kiosk.sh), where the
# desktop keeps its own browser for the HTTP manager. A profile of its own is
# a browser of its own, and `pkill -f uberscan-kiosk-profile` closes just it.
#
# The flags: --kiosk is full screen with no way out but the keyboard; the rest
# keep a cold boot from putting a prompt over the card — no "restore pages?"
# after a power cut (the car's normal way of shutting down), no first-run
# page, no keyring dialog, no translate bar, no update nag. --incognito so a
# power cut never leaves a profile Chromium thinks crashed.

set -u

URL="${URL:-http://localhost:8080/}"
WAIT="${WAIT:-120}"
HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"

# One card at a time. lite/install.sh writes the desktop's autostart in both
# forms Raspberry Pi OS has used (labwc's own file and the XDG one its sessions
# also run), because which one a given image honours has changed between
# releases — and a session that runs both would otherwise open two browsers,
# one over the other. The second start finds the lock held and leaves.
exec 9>"${XDG_RUNTIME_DIR:-/tmp}/uberscan-lite-kiosk.lock"
if command -v flock >/dev/null 2>&1 && ! flock -n 9; then
  exit 0
fi

BROWSER=""
for b in chromium-browser chromium; do
  if command -v "$b" >/dev/null 2>&1; then BROWSER="$b"; break; fi
done
if [ -z "$BROWSER" ]; then
  echo "no chromium on this machine — run lite/install.sh again" >&2
  exit 1
fi

# The server answers /api/lite in either mode; anything at all back is "up".
# Asked at the server's root, not under the page: rpi/install-kiosk.sh opens
# .../live.html, and "${URL%/}/api/lite" made that live.html/api/lite, a 404
# every second for WAIT seconds, then the waiting page, which went on to the
# same address with a "/" on the end: the owner's panel at boot said only
# "not found" (9 Dec 2026).
origin="${URL#*://}"; origin="${URL%%://*}://${origin%%/*}"
probe="$origin/api/lite"
up=0
i=0
while [ "$i" -lt "$WAIT" ]; do
  if command -v curl >/dev/null 2>&1; then
    curl -fsS -m 2 "$probe" >/dev/null 2>&1 && { up=1; break; }
  else
    # No curl (a trimmed image): bash's own /dev/tcp, to the port in the URL.
    hostport="${URL#*://}"; hostport="${hostport%%/*}"
    host="${hostport%%:*}"; port="${hostport##*:}"
    [ "$port" = "$hostport" ] && port=80
    (exec 3<>"/dev/tcp/$host/$port") 2>/dev/null && { up=1; break; }
  fi
  sleep 1
  i=$((i + 1))
done

# Up: the card itself. Not up: the waiting page, as a file:// address with the
# card's address after its `#`. Spelled as a URL here, escaped, rather than
# handed over as a path: Chromium turns a bare path into a file URL by escaping
# a `#` in it, and a checkout under "Uber Scan" has a space to escape too.
OPEN="$URL"
if [ "$up" = 0 ] && [ -f "$HERE/waiting.html" ]; then
  page="$HERE/waiting.html"
  page="${page//%/%25}"; page="${page// /%20}"; page="${page//#/%23}"; page="${page//\?/%3F}"
  OPEN="file://$page#$URL"
  echo "the server did not answer $probe in ${WAIT}s — opening the waiting page" >&2
fi

PROFILE="${XDG_RUNTIME_DIR:-/tmp}/uberscan-kiosk-profile"

# Never a second panel. On the owner's rig (10 Dec 2026) the kiosk opened its
# browser while the usual Chromium — started by the HTTP server manager, on a
# profile of its own — already showed live.html: two browsers each decoding
# the phone's 30 fps view on four cores the reader needs, and a read went from
# about 1.5 s to about 2.4 s for the evening. The lock above cannot see that
# browser (it is not this script), so the running ones are asked here, last,
# once the server has had its WAIT and the desktop's own autostarts theirs: a
# Chromium other than this kiosk's profile whose command line names this
# server (this port over http, HTTPS_PORT over https, on this machine by
# localhost, 127.0.0.1 or one of its own names or addresses) at this page,
# live.html or the lite card is already the panel, and this one stays shut.
# Exit 0, said on stderr (the session's log), never a failure: a desktop that
# retries a failed autostart would only try again. Only the address it was
# STARTED on is seen — a browser navigated to the panel later is not, and nor
# is one opened after this — which is what /api/status's `viewers` (the
# phone-view streams the server is sending) is there to show.
alone_check() {
  command -v pgrep >/dev/null 2>&1 || return 0
  local rest hostport mine port page here w line u uhost uport upath scheme
  rest="${URL#*://}"; hostport="${rest%%/*}"
  page="${rest#"$hostport"}"; page="${page%%[?#]*}"; [ -n "$page" ] || page=/
  port="${hostport##*:}"; [ "$port" = "$hostport" ] && port=80
  mine="${hostport%:*}"
  here=" localhost 127.0.0.1 [::1] $mine $(hostname 2>/dev/null) $(hostname 2>/dev/null).local $(hostname -I 2>/dev/null) "
  while IFS= read -r line; do
    case "$line" in *uberscan-kiosk-profile*|*--type=*) continue ;; esac
    set -f
    # shellcheck disable=SC2086  # split into its words on purpose
    for w in $line; do
      case "$w" in http://*|https://*) : ;; *) continue ;; esac
      scheme="${w%%://*}"; u="${w#*://}"
      uhost="${u%%/*}"; upath="${u#"$uhost"}"; upath="${upath%%[?#]*}"
      [ -n "$upath" ] || upath=/
      uport="${uhost##*:}"
      if [ "$uport" = "$uhost" ]; then
        if [ "$scheme" = https ]; then uport=443; else uport=80; fi
      fi
      uhost="${uhost%:*}"
      case "$here" in *" $uhost "*) : ;; *) continue ;; esac
      if [ "$scheme" = http ]; then [ "$uport" = "$port" ] || continue
      else [ "$uport" = "${HTTPS_PORT:-8443}" ] || continue; fi
      case "$upath" in "$page"|/live.html|/lite/lite.html) : ;; *) continue ;; esac
      set +f
      echo "the panel is already open in another browser ($w) — not opening a second one:" \
           "two browsers decoding the phone view slow every read. Close that one and start" \
           "this again, or keep it and turn the kiosk off." >&2
      return 1
    done
    set +f
  done < <(pgrep -af chromium 2>/dev/null)
  return 0
}
alone_check || exit 0

exec "$BROWSER" --kiosk --incognito --user-data-dir="$PROFILE" --noerrdialogs --disable-infobars \
  --no-first-run --disable-session-crashed-bubble --password-store=basic \
  --disable-translate --disable-features=Translate \
  --check-for-update-interval=31536000 --autoplay-policy=no-user-gesture-required \
  "$OPEN"
