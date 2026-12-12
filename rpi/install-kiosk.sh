#!/usr/bin/env bash
# Open the driving panel (live.html) full screen on the car's display at boot.
#
#   sudo bash rpi/install-kiosk.sh            # on
#   sudo bash rpi/install-kiosk.sh off        # back to an ordinary desktop
#   PORT=8081 sudo bash rpi/install-kiosk.sh  # a server on another port
#
# The owner's snap of 5 Dec 2026 showed the panel in an ordinary Chromium
# window at 1024x600: the tab strip and the address bar took 165 of the 600
# rows, so the phone's picture had 435. Full screen gives it all 600 — about
# 40% more phone on the glass, every minute of a shift, with nothing pressed.
#
# It runs lite/kiosk.sh, the lite card's own launcher, pointed at live.html:
# that already waits for the server before opening (a browser that loads
# first shows "can't be reached" for good, and the car has no F5), opens a
# waiting page that retries if the server is slow, finds Chromium by either
# name, and keeps a power cut from putting a "restore pages?" prompt over the
# glass. Written into both autostarts Raspberry Pi OS has used (labwc's file
# and the XDG entry), each line carrying a marker so a re-run replaces it and
# `off` removes it; the launcher's lock keeps it to one browser.
#
# Desktop autologin on and screen blanking off, where raspi-config is: a car
# has no keyboard to log in with, and a screen that sleeps mid-shift looks
# exactly like a dead rig. The rest of the desktop is untouched; the HTTP
# manager is still reached from a phone or a laptop.
#
# ...and the desktop's usual browser must not show the panel too. On the
# owner's rig (10 Dec 2026) the HTTP manager's Chromium already had live.html
# open when the kiosk opened its own: two browsers decoding the phone view,
# and every read about 0.9 s slower. lite/kiosk.sh now stays shut when it sees
# one already there at boot (and says so in the session's log), and
# /api/status's `viewers` counts the streams; the closing lines below say it
# where the owner reads it, so the usual browser goes back to the manager.

set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "run with sudo: sudo bash $0 ${1:-}" >&2
  exit 1
fi

MODE="${1:-on}"
case "$MODE" in on|off) : ;; *) echo "usage: sudo bash $0 [off]" >&2; exit 1 ;; esac

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="${SUDO_USER:-$(logname 2>/dev/null || echo pi)}"
RUN_HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
RUN_HOME="${RUN_HOME:-/home/$RUN_USER}"
PORT="${PORT:-8080}"
case "$PORT" in ''|*[!0-9]*) echo "PORT is a number (not '$PORT')" >&2; exit 1 ;; esac
MARK="# uberscan-panel"
LABWC="$RUN_HOME/.config/labwc/autostart"
ENTRY="$RUN_HOME/.config/autostart/uberscan-panel.desktop"

# The path in double quotes, one word to all three readers: the labwc
# autostart's shell, the desktop entry's Exec= (the XDG spec's quoting), and
# env's own argument list. A checkout under "Uber Scan" would otherwise run
# bash on ".../Uber" (tools/test_installers.py holds this).
KIOSK_CMD="env URL=http://localhost:$PORT/live.html bash \"$PROJECT/lite/kiosk.sh\""

# A file this script does not own, less its own marked line.
drop_line() {
  local file="$1"
  [ -f "$file" ] || return 0
  grep -vF "$MARK" "$file" > "$file.panel-tmp" || true
  mv "$file.panel-tmp" "$file"
}

if [ "$MODE" = off ]; then
  drop_line "$LABWC"
  rm -f "$ENTRY"
  echo "the panel no longer opens full screen at boot (autologin and blanking left as they are)."
  exit 0
fi

mkdir -p "$(dirname "$LABWC")"
touch "$LABWC"
drop_line "$LABWC"
printf '%s & %s\n' "$KIOSK_CMD" "$MARK" >> "$LABWC"
mkdir -p "$(dirname "$ENTRY")"
cat > "$ENTRY" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Uber Scan panel
Comment=The driving panel, full screen (rpi/install-kiosk.sh, lite/kiosk.sh)
Exec=$KIOSK_CMD
X-GNOME-Autostart-enabled=true
DESKTOP
chown -R "$RUN_USER": "$(dirname "$LABWC")" "$(dirname "$ENTRY")" 2>/dev/null || true

if command -v raspi-config >/dev/null 2>&1; then
  raspi-config nonint do_boot_behaviour B4 || true
  raspi-config nonint do_blanking 1 || true
else
  echo "note: no raspi-config — turn on desktop autologin and turn off screen"
  echo "      blanking yourself, or the panel will wait behind a login screen."
fi

cat <<EOF
the panel opens full screen at the next boot: http://localhost:$PORT/live.html
  to try it now:  env URL=http://localhost:$PORT/live.html bash "$PROJECT/lite/kiosk.sh" &
  to leave it:    Alt+F4 with a keyboard, or ssh in and: pkill -f uberscan-kiosk-profile
  to turn it off: sudo bash rpi/install-kiosk.sh off
the usual browser should not also show live.html: two panels decoding the phone
view slow every read. The kiosk stays shut if one is already open at boot, and
http://localhost:$PORT/api/status says how many are watching ("viewers").
EOF
