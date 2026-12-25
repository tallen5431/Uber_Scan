# Uber Scan lite

A camera reads the offer on your phone, and a screen beside it shows one big
card: **ACCEPT**, **CLOSE CALL** or **PASS**, the dollars per hour in large
type, and under it the card's raw dollars per hour and per mile, then the pay,
the minutes and the miles — judged against *your* target and *your* cost per
mile. When a card is on the phone but its pay could not be read, it says
**CHECK THE PHONE** and why. Nothing to touch. It
starts with the car.

It is the same program as the full rig, with the experimental half switched
off — not a copy of it. Every fix to how a card is read, and every rule that
stops a misread payout from becoming a green ACCEPT, reaches lite the day it
is made. (Why it is built that way is in [../CLAUDE.md](../CLAUDE.md) and in
AUDITS.md under Settled.)

## What it does

- Watches the phone with its own camera, aims and calibrates itself the first
  time (the card's bottom line says "aim the camera at the phone", then
  "calibrating"), and reads every Uber and DoorDash offer that appears.
- Draws one card, readable from the driver's seat: the verdict word and its
  colour, $/hr large, then pay, minutes, miles and $/mi, and a line saying
  what the target was, whether running costs came off it and how much of the
  pay was the app's Boost+ or Peak Pay.
- Says when it is unsure rather than guessing: **CHECK THE PAY**, **CHECK THE
  TIME**, **NOT AN OFFER**, a **?** after a verdict that is not settled yet,
  **pay ?** when the payout came from a card the rig had to go looking for, and
  no verdict at all for a payout cut by the edge of the box.
- Says the verdict aloud, if a speaker is fitted (optional).
- Keeps a small log of the offers it read, on the Pi (`rpi/journal.jsonl`).
- A quiet status line at the bottom: **camera ok**, **no card**,
  **calibrating**, **LOW POWER — check the power lead**, **not connected**.

## What it does not do

Lite switches off everything that needs the NucBox (a home server some full
rigs talk to), a touch screen, or a lot of the Pi's time:

| Off in lite | Kept in lite |
|---|---|
| NucBox search, routes and streets — and with them pins, maps, map labels, the fastest order, store searches | The camera, its aim, calibration |
| Map view and the map pins it posts | ▣ Set box and the settings, from a phone on the same Wi-Fi |
| DoorDash's map-label reads and the map bands (scanner threads) | The reader and every money-safety rule |
| The places report and the shift report | The verdict: $/hr, $/mi, pay, minutes, miles, against your target and cost per mile |
| Earnings screenshots, snaps and the Trends tab | Spoken verdict (optional) |
| Journal sync to a machine at home | The offers log, on the Pi |

The page at `/api/lite` on the rig lists the same, from the running program.

## What you need

Three tiers. Only the first has been run as a rig; the others are what we
expect to work and what to watch for. If you try one, `tools/pi_bench.py`
tells you how it compares (see **Judging a board** below).

### 1. Recommended — the tested class

| Part | Notes |
|---|---|
| Raspberry Pi 4, 4 GB (or Pi 5, 4 GB) | The full rig runs on a Pi 4. A Pi 5 is faster; its camera cable is the narrow 22-pin one (buy the matching cable). |
| Raspberry Pi Camera Module 3 (12 MP, autofocus) | The owner's rig uses an Arducam 16 MP autofocus module (IMX519), which needs a driver; Camera Module 3 is the same class, works with Raspberry Pi OS out of the box and is the one to buy. Not yet run on a lite build. |
| 5–7" HDMI display, 800x480 or 1024x600 | No touch needed. A 3.5" 480x320 also fits the card. |
| Quality 12 V → USB-C 5 V 3 A car adapter, and a short, thick cable | The most common fault in a car. A weak supply shows as **LOW POWER** on the card, slows the Pi and can corrupt its card. Pi 5: a 5 V 5 A supply. |
| Case with a heatsink and fan | A parked car in summer is an oven. |
| 32 GB high-endurance microSD | "High endurance" (made for dashcams) survives power cuts and constant writing far better. |
| A mount holding the phone and the camera together | The camera must not move relative to the phone. One bracket, not two mounts. About 25 cm from the screen, square-on. |
| Speaker (optional) | For spoken verdicts. USB or a small amplified speaker on the 3.5 mm jack (Pi 4). |

### 2. Budget — untested

Cheaper, and not yet tried. Expect to tune.

- **Raspberry Pi Zero 2 W** (512 MB, four Cortex-A53 cores). Expect reads
  about 3–4× slower than a Pi 4. RAM is tight for node, python and tesseract
  together, and a full browser on top is too much: run it with `KIOSK=lcd`
  and a small SPI panel (below), or `KIOSK=none` and a phone or tablet as the
  display, or no display and spoken verdicts. Its camera connector is the narrow 22-pin one — buy the Zero
  camera cable. Lite starts no map label read and none of the rescue's
  reads ahead on the spare cores (rpi/scan_pi.py, `spares`), so at most the
  paired read's two tesseracts are loaded and reading — the same answers,
  one rescue read after another — and `UBERSCAN_OCR_SLOTS` (rpi/pipeline.py's
  gate for four) has nothing to hold back on lite. Not yet measured on a
  Zero; time it with `tools/pi_bench.py`.
- **A used Raspberry Pi 3B+** (1 GB). Slower than a Pi 4, more room than a
  Zero.
- **A 5 MP OV5647 camera clone.** Fixed focus is fine on a fixed mount: set
  the focus once, by turning the lens, at the distance the phone sits.
- **A 3.5" 480x320 screen** (SPI or HDMI). The card is checked at that size,
  in the browser and as `KIOSK=lcd` paints it with no browser (a 2.8"
  320x240 too).
- **No screen at all**, with spoken verdicts through a small speaker.
- **An old phone or tablet as the display**, on the same Wi-Fi as the Pi
  (the Pi's own hotspot, or the car's): it just opens
  `http://<the-pi>:8080/` in its browser. Nothing to install on it.

### 3. Judging a board

`python3 tools/pi_bench.py` times the reads this program makes, on screens it
draws itself — no camera, no phone, safe beside the running service. Compare
with a Pi 4:

| Read | Pi 4 |
|---|---|
| Uber card | 392 ms median |
| DoorDash rescue (the slow card) | about 1.0–1.2 s |

A board two or three times slower than that still reads every offer, a beat
later. Much slower, and a card can come and go before it is read.

### Memory

Measured on the development machine (64-bit, not a Pi), lite on:

| Process | Resident |
|---|---|
| The server (`server.js`), idle | about 62 MB (the same with lite off: it is the same program) |
| The scanner's code loaded (python, OpenCV, numpy), before the camera | about 50 MB |
| The `KIOSK=lcd` painter (`rpi/lite_screen.py`), a card drawn | about 42 MB |

Not yet measured on a Pi: the scanner with the camera running and tesseract
reading (each camera frame at the default mode is about 12 MB), and Chromium,
which on its own commonly takes 150 MB or more — which is why a Zero 2 W
should leave the browser to a phone, or use `KIOSK=lcd`, whose painter is
not yet measured on a Pi either.

A read on lite copies only the phone's part of the camera picture, not the
whole 12 MB frame: the screen's outline with a small margin round it, 3.4 MB
for a phone 680 px across in the frame and 3.9 MB for one 720 px
(`tools/pi_bench.py --copy`), and the same for the paired read's second
frame, so a slow read on a Zero holds about 7 to 8 MB alive rather than 24 (rpi/pipeline.py, `read_window`; rpi/scan_pi.py, `copy_window`). The
camera itself still sees, and the scanner still follows, the whole field — a
phone that moves in its mount is found again exactly as before, and the
live picture ▣ Set box is drawn on is the whole scene. Not touched: the
camera's own four 12 MB buffers, which are the bigger share of a Zero's
memory and a later, measured step. Time the copy with
`python3 tools/pi_bench.py --copy`.

## Setting it up

On a fresh **Raspberry Pi OS Bookworm** (Lite or with Desktop), with the
camera, the display and the network connected:

```sh
sudo apt install -y git
git clone -b lite <this repository's address> uberscan
cd uberscan
sudo bash lite/install.sh
```

That installs what it needs (the camera library, OpenCV, tesseract, node,
espeak-ng, the browser), sets the program to start with the Pi with lite on,
and opens the card full screen on the display at every boot:

- **With a desktop**, from the desktop's autostart, with autologin on and
  screen blanking off.
- **Without one (Lite)**, through `cage`, a one-window kiosk, on the screen
  the Pi boots to.

If the program is slow to start (a Zero 2 W's first boot), the screen says
**WAITING FOR THE SERVER** and opens the card by itself once it answers.

Options, given before `bash`:

```sh
sudo SPEAK=0 bash lite/install.sh        # no spoken verdicts
sudo KIOSK=none bash lite/install.sh     # no browser on the Pi: a phone or tablet shows the card
sudo KIOSK=lcd PANEL=st7796 bash lite/install.sh   # no browser at all: the card on a small SPI panel
sudo APT=0 bash lite/install.sh          # skip the packages (re-running with no network)
```

### KIOSK=lcd: a small panel, no browser

For a 3.5" or 2.8" SPI panel, and for a Zero 2 W, which has no room for
Chromium. The card is painted straight into the panel's framebuffer by
`rpi/lite_screen.py`, a small Python process (PIL and numpy; about 42 MB
resident on the development machine, 64-bit, against the browser's 150 MB
or more) that follows
the server's event stream exactly as the page does and says exactly what the
page says: its words are a twin of the page's (`rpi/card_words.py`, held
equal to `lite/lite.html` and `card-words.js` by one shared corpus), so a
verdict, CHECK THE PHONE, a stale card or the status line read the same on
either. It decides nothing; the verdict arrives finished.

What `KIOSK=lcd` does:

- installs `python3-pil` and `fonts-dejavu-core`, and no browser;
- removes both browser kiosks (cage's unit and the desktop autostart), and on
  a desktop image boots to the console: a compositor would take the panel;
- takes the login off tty1 and adds `consoleblank=0 vt.global_cursor_default=0`
  to the kernel command line, so nothing is drawn over the card or blanks it;
- writes `uberscan-screen.service`, which starts after the server, finds the
  panel by its driver's name in `/sys/class/graphics/fb*/name`, restarts if
  it fails (no panel yet is a failure, so a late panel is found), and blacks
  the panel after every stop;
- prints the lines the panel needs in `/boot/firmware/config.txt`, for the
  PANEL named: `st7796` (480x320), `ili9488` (480x320) or `ili9341`
  (320x240). With no PANEL it prints the choices and writes nothing. The pins
  printed are the common hat's (DC 24, reset 25, backlight 18): check yours.

What it leaves to you, because it could not be checked here:

- **The panel's init commands.** The ST7796 and ILI9488 go through the
  kernel's generic `panel-mipi-dbi` driver (the `mipi-dbi-spi` overlay), which
  reads the controller's start-up commands from `/lib/firmware/<name>.bin`.
  The file is the 15 bytes `MIPI DBI` padded with zeros, a version byte `1`,
  then each command as `command, count, parameters…` (a delay is command
  `0x00` with one parameter, the milliseconds). Write it with the
  `mipi-dbi-cmd` tool from the `notro/panel-mipi-dbi` project, from your
  panel seller's init table, ending with `0x11` (sleep out), a 120 ms delay
  and `0x29` (display on). A wrong table is a white screen with nothing in
  the log but `dmesg`. The ILI9341 needs none: the kernel's `fbtft` driver
  carries its own, and is what `PANEL=ili9341` prints.
- **The ILI9488's colour.** Over SPI it takes 18-bit colour only, and the
  stock overlay has no setting for it; it needs a small overlay of your own
  setting `format = "b6x2g6x2r6x2"` on the panel node. Untested.
- **Which framebuffer.** If the panel's driver is not one the painter knows
  by name, give it one: `LCD_ARGS="--fb /dev/fb1"` (or `--fb-name <prefix>`)
  before `bash`. `python3 rpi/lite_screen.py --png card.png --case accept`
  draws one card to a file, with no panel, to see what it will look like.

Not yet measured: the painter's memory and draw time on a Zero 2 W, the
frame time on a real panel (about 50 ms of SPI per full ST7796 frame at
48 MHz by arithmetic, and the card is redrawn only when what it says
changes), and any of the three panels on this rig at all. The card's fit is
measured, at 480x320 and 320x240, by `rpi/test_lite_screen.py`.

Then:

1. Put the phone in the mount with its screen on, brightness up and
   auto-brightness off. The card says **AIM THE CAMERA** until the phone fills
   enough of the picture, then **CALIBRATED**, then **WAITING FOR AN OFFER**.
2. Set your target and cost per mile from a phone on the same Wi-Fi:
   `http://<the-pi>:8080/index.html` (the ⚙︎ settings). The default target is
   $25/hr.
3. If the card is not being found, draw the box yourself: open
   `http://<the-pi>:8080/live.html` on the phone and press **▣ Set box**.
4. Reboot once and watch it come back by itself.

The log, if something is wrong: `journalctl -u uberscan -f`.

Trying lite on a full rig for one boot, without installing anything: stop the
service and start the server with the switch on, `sudo systemctl stop
uberscan && LITE=1 npm start`, then open `http://<the-pi>:8080/` — the card.
`sudo systemctl start uberscan` puts the full rig back.

## Safety

- **Place the display where a glance does not take your eyes off the road** —
  near your line of sight, never where you have to look down or away. Do not
  block airbags, the windscreen's swept area or your view of the mirrors.
- Read the card only when it is safe to. The verdict is advice about money;
  driving comes first.
- Check local law on mounting screens and phones in a vehicle.
- The rig never touches the phone: you accept or decline on the phone
  yourself, as always.

## Updating

```sh
cd uberscan
git pull
sudo bash lite/install.sh
```

The `lite` branch only ever receives builds that passed the full test suite.
Re-running the installer is safe: it only installs what is missing and
rewrites its own files.

Or let it update itself (a timer, not a thread, so a Zero 2 W pays nothing for
it between runs). Until the `lite` branch exists it follows `main`:

```sh
sudo bash tools/install-autoupdate.sh rig                  # follows main
sudo bash tools/install-autoupdate.sh rig --branch lite    # once lite exists
```

It tries every hour the Pi is on and updates once a driver day, only when the
rig has been on, quiet and still for 90 minutes outside the lunch and dinner
rushes — parked with the engine running, or on a charger. A rig that is only
ever on while driving never meets that, and the three commands above are still
how it updates. A change to this installer's package list is always left for
them (README.md, "Updating itself").

After an update the card loads the new version of itself, once, when it has
shown no verdict for half a minute and the car is not moving — never under a
card. Until then, or if it already tried once for that version, the status
line says **camera ok · new version — reload**; a restart of the Pi does it.

## Coming

- **Read-only filesystem and a watchdog** (milestone 2): so cutting the
  ignition never corrupts the SD card, and a hung Pi restarts itself.
- **First-boot setup page behind a QR code** (milestone 3): the card shows a
  QR code the first time; scan it with the phone to set the Wi-Fi, the target
  and the cost per mile, and to draw the box.
- **A ready-made SD image** through releases, so setting up is "write the
  card, plug it in".
- **Budget boards measured**: the Zero 2 W and an OV5647 camera, timed with
  `tools/pi_bench.py` and the memory measured with the camera running.
