#!/usr/bin/env bash
# Install the lite edition on a Raspberry Pi: it boots straight to the offer card.
#
#   sudo bash lite/install.sh                  # verdicts spoken aloud too
#   sudo SPEAK=0 bash lite/install.sh          # the card only, nothing said
#   sudo KIOSK=none bash lite/install.sh       # no browser on this Pi's display
#                                              # (a phone or tablet shows the card)
#   sudo KIOSK=cage bash lite/install.sh       # force the no-desktop kiosk
#   sudo KIOSK=lcd PANEL=st7796 bash lite/install.sh
#                                              # no browser at all: the card painted
#                                              # straight onto a small SPI panel
#                                              # (rpi/lite_screen.py); PANEL is
#                                              # st7796, ili9488 or ili9341
#
# For a fresh Raspberry Pi OS Bookworm, Lite or with Desktop. Safe to run again:
# every step either installs what is missing or rewrites a file this script
# owns, and the desktop entries it adds are found by a marker and replaced, not
# appended twice. Running it again after `git pull` is how a lite rig updates
# (lite/README.md).
#
# What it does, in order:
#   1. the packages: the camera (python3-picamera2), the picture work
#      (python3-opencv), the reader (tesseract-ocr, pytesseract), the server
#      (nodejs), curl for the kiosk's wait, espeak-ng unless SPEAK=0, and the
#      browser and, on Lite, cage. --no-install-recommends, because
#      picamera2's recommends pull a Qt desktop onto a Lite image and a Zero
#      2 W has 512 MB to hold node, python and tesseract in (lite/README.md).
#   2. the service: rpi/install-service.sh with LITE=1 — the same unit the
#      full rig runs, with one more line. Not a second unit, so a fix to how
#      the rig starts (StartLimitIntervalSec, the autopilot, the audio
#      groups) reaches lite the day it is made.
#   3. the kiosk: lite/kiosk.sh at boot, which waits for the server and opens
#      the card full screen. With a desktop, from its autostart, with
#      autologin turned on and screen blanking off; without one, `cage` (a
#      one-window Wayland compositor) on tty1 from a systemd unit. Or, with
#      KIOSK=lcd, no browser and no compositor: rpi/lite_screen.py paints the
#      card into the panel's framebuffer from its own unit, and the lines the
#      panel needs in config.txt are printed for the PANEL named (lite/README.md).
#
# Not here yet, and said in lite/README.md as coming: the read-only
# filesystem with a watchdog, and the first-boot setup page behind a QR code.

set -euo pipefail

if [ "$(id -u)" -ne 0 ]; then
  echo "run with sudo: sudo bash $0" >&2
  exit 1
fi

PROJECT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RUN_USER="${SUDO_USER:-$(logname 2>/dev/null || echo pi)}"
RUN_HOME="$(getent passwd "$RUN_USER" | cut -d: -f6)"
RUN_HOME="${RUN_HOME:-/home/$RUN_USER}"
SPEAK="${SPEAK:-1}"
KIOSK="${KIOSK:-auto}"
# APT=0 skips the packages, for a re-run with no network (the car's usual
# state) when only the kiosk or the unit needs rewriting.
APT="${APT:-1}"
# The marker the desktop entries carry, so a re-run replaces its own line.
MARK="# uberscan-lite"
# KIOSK=lcd only: which SPI panel, for the config.txt lines it prints. None is
# guessed: the wrong controller's lines give a white screen and nothing else.
PANEL="${PANEL:-}"
# ...and anything for rpi/lite_screen.py's command line (--fb /dev/fb1,
# --fb-name, --size), for a panel it does not find by itself.
LCD_ARGS="${LCD_ARGS:-}"

case "$KIOSK" in
  auto|desktop|cage|none|lcd) : ;;
  *) echo "KIOSK is auto, desktop, cage, none or lcd (not '$KIOSK')" >&2; exit 1 ;;
esac
case "$PANEL" in
  ""|st7796|ili9488|ili9341) : ;;
  *) echo "PANEL is st7796, ili9488 or ili9341 (not '$PANEL')" >&2; exit 1 ;;
esac

# Desktop or not, judged by what is installed rather than what is running: the
# script is usually run over ssh, where no session is.
has_desktop() {
  command -v labwc >/dev/null 2>&1 || command -v wayfire >/dev/null 2>&1 \
    || command -v startlxde-pi >/dev/null 2>&1 || [ -d /etc/xdg/lxsession ]
}
if [ "$KIOSK" = "auto" ]; then
  if has_desktop; then KIOSK=desktop; else KIOSK=cage; fi
fi

echo "lite edition: installing for $RUN_USER from $PROJECT (kiosk: $KIOSK)"

# --- 1. packages -------------------------------------------------------------
if [ "$APT" = "1" ]; then
  pkgs=(python3-picamera2 python3-opencv python3-numpy tesseract-ocr
        python3-pytesseract nodejs curl)
  [ "$SPEAK" = "1" ] && pkgs+=(espeak-ng)
  [ "$KIOSK" = "cage" ] && pkgs+=(cage)
  # The painter's two: PIL to draw the card and DejaVu Sans to draw it in,
  # the face rpi/test_lite.py measured the page's fit in. numpy is above.
  [ "$KIOSK" = "lcd" ] && pkgs+=(python3-pil fonts-dejavu-core)
  apt-get update
  apt-get install -y --no-install-recommends "${pkgs[@]}"
  if [ "$KIOSK" != "none" ] && [ "$KIOSK" != "lcd" ]; then
    # The browser's package was renamed after Bookworm; whichever exists.
    apt-get install -y --no-install-recommends chromium-browser \
      || apt-get install -y --no-install-recommends chromium
  fi
  # pytesseract is a Debian package on Bookworm; on an image without it, the
  # route the full rig's README gives.
  if ! python3 -c 'import pytesseract' >/dev/null 2>&1; then
    pip3 install pytesseract --break-system-packages
  fi
fi

# --- 2. the service, as the full rig's, with LITE=1 --------------------------
LITE=1 SPEAK="$SPEAK" SUDO_USER="$RUN_USER" bash "$PROJECT/rpi/install-service.sh"

# --- 3. the kiosk -------------------------------------------------------------
# The path in double quotes, which all three readers below take as one word:
# the labwc autostart (a shell line), the desktop entry's Exec= (the XDG spec's
# quoting) and cage's unit's ExecStart= (systemd's). Bare, a checkout under
# "Uber Scan" ran bash on ".../Uber" and the card never opened.
KIOSK_CMD="bash \"$PROJECT/lite/kiosk.sh\""

# A line in a file this script does not own, replaced by its marker.
put_line() {
  local file="$1" line="$2"
  mkdir -p "$(dirname "$file")"
  touch "$file"
  grep -vF "$MARK" "$file" > "$file.lite-tmp" || true
  printf '%s %s\n' "$line" "$MARK" >> "$file.lite-tmp"
  mv "$file.lite-tmp" "$file"
  chown -R "$RUN_USER": "$(dirname "$file")"
}

if [ "$KIOSK" = "desktop" ]; then
  # labwc (Bookworm's desktop since late 2024) runs its own autostart file...
  put_line "$RUN_HOME/.config/labwc/autostart" "$KIOSK_CMD &"
  # ...and the XDG autostart, which the LXDE (X11) and wayfire sessions run
  # too. Both are written; kiosk.sh's lock keeps it to one browser.
  mkdir -p "$RUN_HOME/.config/autostart"
  cat > "$RUN_HOME/.config/autostart/uberscan-lite.desktop" <<DESKTOP
[Desktop Entry]
Type=Application
Name=Uber Scan lite card
Comment=The offer card, full screen (lite/kiosk.sh)
Exec=$KIOSK_CMD
X-GNOME-Autostart-enabled=true
DESKTOP
  chown -R "$RUN_USER": "$RUN_HOME/.config/autostart"
  # Log in by itself and never blank: a car has no keyboard to log in with,
  # and a screen that sleeps mid-shift looks exactly like a dead rig.
  if command -v raspi-config >/dev/null 2>&1; then
    raspi-config nonint do_boot_behaviour B4 || true
    raspi-config nonint do_blanking 1 || true
  else
    echo "note: no raspi-config — turn on desktop autologin and turn off screen"
    echo "      blanking yourself, or the card will wait behind a login screen."
  fi
  # A cage unit from an earlier KIOSK=cage run would fight the desktop for tty1.
  if [ -f /etc/systemd/system/uberscan-kiosk.service ]; then
    systemctl disable --now uberscan-kiosk.service || true
    rm -f /etc/systemd/system/uberscan-kiosk.service
    systemctl enable getty@tty1.service || true
  fi
elif [ "$KIOSK" = "cage" ]; then
  # No desktop: cage runs one fullscreen app as the user on tty1, with a
  # login session from PAM so it gets the display and input devices. The
  # pattern cage's own docs give for a kiosk; getty is moved off tty1 for it.
  usermod -aG video,render,input "$RUN_USER" 2>/dev/null || true
  cat > /etc/systemd/system/uberscan-kiosk.service <<UNIT
[Unit]
Description=Uber Scan lite — the offer card on the attached display
After=uberscan.service systemd-user-sessions.service plymouth-quit-wait.service
Wants=uberscan.service
Conflicts=getty@tty1.service
StartLimitIntervalSec=0

[Service]
Type=simple
User=$RUN_USER
PAMName=login
TTYPath=/dev/tty1
TTYReset=yes
TTYVHangup=yes
StandardInput=tty
UtmpIdentifier=tty1
UtmpMode=user
ExecStart=/usr/bin/cage -s -- $KIOSK_CMD
# The browser is the only thing on the glass: if it dies, start it again.
Restart=always
RestartSec=5

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl disable getty@tty1.service || true
  systemctl enable uberscan-kiosk.service
  systemctl restart uberscan-kiosk.service || true
  # ...and a desktop entry from an earlier KIOSK=desktop run, gone.
  rm -f "$RUN_HOME/.config/autostart/uberscan-lite.desktop"
elif [ "$KIOSK" = "lcd" ]; then
  # No browser and no compositor: either would take the panel. cage and
  # labwc open every DRM card there is, the SPI panel's among them, and a
  # framebuffer written under a DRM master is never shown (the symptom
  # reported as "panel-mipi-dbi works on the console but not under
  # Wayland"). So both earlier kiosks go, and a desktop image boots to the
  # console instead of its desktop.
  if [ -f /etc/systemd/system/uberscan-kiosk.service ]; then
    systemctl disable --now uberscan-kiosk.service || true
    rm -f /etc/systemd/system/uberscan-kiosk.service
  fi
  rm -f "$RUN_HOME/.config/autostart/uberscan-lite.desktop"
  if [ -f "$RUN_HOME/.config/labwc/autostart" ]; then
    grep -vF "$MARK" "$RUN_HOME/.config/labwc/autostart" > "$RUN_HOME/.config/labwc/autostart.lite-tmp" || true
    mv "$RUN_HOME/.config/labwc/autostart.lite-tmp" "$RUN_HOME/.config/labwc/autostart"
  fi
  if has_desktop; then
    if command -v raspi-config >/dev/null 2>&1; then
      raspi-config nonint do_boot_behaviour B1 || true
    else
      echo "note: a desktop is installed — boot it to the console, or its compositor"
      echo "      takes the panel and the card is never seen."
    fi
  fi
  # ...and the console kept off the glass: no login prompt or cursor drawn
  # over the card if the panel is the console's framebuffer, and no blanking
  # it black after ten idle minutes, which looks exactly like a dead rig.
  # --now: the login stopped at once, not left drawing over the card until
  # the reboot.
  systemctl disable --now getty@tty1.service || true
  usermod -aG video "$RUN_USER" 2>/dev/null || true
  CMDLINE="${CMDLINE:-}"
  if [ -z "$CMDLINE" ]; then
    for f in /boot/firmware/cmdline.txt /boot/cmdline.txt; do
      [ -f "$f" ] && { CMDLINE="$f"; break; }
    done
  fi
  if [ -n "$CMDLINE" ] && [ -f "$CMDLINE" ]; then
    line="$(head -n 1 "$CMDLINE")"
    for word in consoleblank=0 vt.global_cursor_default=0; do
      case " $line " in *" $word "*) : ;; *) line="$line $word" ;; esac
    done
    printf '%s\n' "$line" > "$CMDLINE.lite-tmp" && mv "$CMDLINE.lite-tmp" "$CMDLINE"
  else
    echo "note: no cmdline.txt found — add consoleblank=0 vt.global_cursor_default=0 to"
    echo "      the kernel command line yourself."
  fi
  # The painter: after the server it follows, restarted if it fails (no
  # panel yet is a failure, so a panel that comes up late is found), and the
  # panel blacked again after any stop, the one it could not catch included:
  # an LCD keeps its last frame, and the last frame may be an ACCEPT.
  cat > /etc/systemd/system/uberscan-screen.service <<UNIT
[Unit]
Description=Uber Scan lite — the offer card painted on the attached panel
After=uberscan.service
Wants=uberscan.service
StartLimitIntervalSec=0

[Service]
Type=simple
User=$RUN_USER
SupplementaryGroups=video
ExecStart=/usr/bin/python3 "$PROJECT/rpi/lite_screen.py" $LCD_ARGS
ExecStopPost=-/usr/bin/python3 "$PROJECT/rpi/lite_screen.py" --blank $LCD_ARGS
Restart=on-failure
RestartSec=10
StandardOutput=journal
StandardError=journal

[Install]
WantedBy=multi-user.target
UNIT
  systemctl daemon-reload
  systemctl enable uberscan-screen.service
  systemctl restart uberscan-screen.service || true
  # The panel's lines for config.txt: printed, not written, and only for the
  # panel named. Pins are the common 3.5" hat's (DC 24, RST 25, backlight 18):
  # check them against the board's own schematic.
  echo
  case "$PANEL" in
    st7796)
      cat <<'PANEL'
Add to /boot/firmware/config.txt (an ST7796S, 480x320, RGB565), then reboot:

  dtoverlay=mipi-dbi-spi,spi0-0,speed=48000000
  dtparam=compatible=st7796s\0panel-mipi-dbi-spi
  dtparam=width=480,height=320,width-mm=74,height-mm=49
  dtparam=reset-gpio=25,dc-gpio=24,backlight-gpio=18
  dtparam=write-only

It also needs its init commands as /lib/firmware/st7796s.bin, which this
script does not write: see "KIOSK=lcd" in lite/README.md for the steps.
PANEL
      ;;
    ili9488)
      cat <<'PANEL'
Add to /boot/firmware/config.txt (an ILI9488, 480x320), then reboot:

  dtoverlay=mipi-dbi-spi,spi0-0,speed=48000000
  dtparam=compatible=ili9488\0panel-mipi-dbi-spi
  dtparam=width=480,height=320
  dtparam=reset-gpio=25,dc-gpio=24,backlight-gpio=18
  dtparam=write-only

Over SPI an ILI9488 takes 18-bit colour only, which the stock overlay cannot
ask for (it has no `format`): it also needs a small overlay of your own and
/lib/firmware/ili9488.bin. Both are manual steps in lite/README.md, untested.
PANEL
      ;;
    ili9341)
      cat <<'PANEL'
Add to /boot/firmware/config.txt (an ILI9341, 320x240), then reboot. The
kernel's own driver, which needs no file of init commands:

  dtoverlay=fbtft,spi0-0,ili9341,bgr,reset_pin=25,dc_pin=24,led_pin=18,rotate=90,speed=32000000

(or mipi-dbi-spi with width=320,height=240 and an ili9341.bin, as lite/README.md says)
PANEL
      ;;
    *)
      cat <<'PANEL'
No PANEL named, so no config.txt lines: run it again with the panel's
controller to see them, or follow lite/README.md:

  sudo KIOSK=lcd PANEL=st7796  bash lite/install.sh   # 3.5" 480x320, ST7796S
  sudo KIOSK=lcd PANEL=ili9488 bash lite/install.sh   # 3.5" 480x320, ILI9488
  sudo KIOSK=lcd PANEL=ili9341 bash lite/install.sh   # 2.8" 320x240, ILI9341
PANEL
      ;;
  esac
fi

# A painter from an earlier KIOSK=lcd run, gone with any other choice: a
# browser and a painter on one panel fight for it.
if [ "$KIOSK" != "lcd" ] && [ -f /etc/systemd/system/uberscan-screen.service ]; then
  systemctl disable --now uberscan-screen.service || true
  rm -f /etc/systemd/system/uberscan-screen.service
  # ...and the console's login back where the lcd run took it off, but for
  # cage, which keeps tty1 for itself.
  [ "$KIOSK" != "cage" ] && { systemctl enable getty@tty1.service || true; }
fi

cat <<DONE

The lite edition is installed and started, as $RUN_USER, from $PROJECT.

  The card:        http://localhost:8080/   (opens on this Pi's display at boot)
  From a phone:    http://<this-pi>:8080/live.html   for ▣ Set box
                   http://<this-pi>:8080/index.html  for the target and cost per mile
  The log:         journalctl -u uberscan -f

The first start aims and calibrates itself: put the phone in the mount with
an offer or any screen up, and watch the card's bottom line. Reboot once to
see it come up on its own.
DONE
if [ "$KIOSK" = "lcd" ]; then
  echo
  echo "  The panel:       painted by rpi/lite_screen.py, no browser"
  echo "                   journalctl -u uberscan-screen -f"
fi
