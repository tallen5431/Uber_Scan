# Raspberry Pi scanner (IMX519)

The Pi does everything: its own camera watches the phone screen, and the Pi
reads the offer and tells you the rate. No second device is involved in the
reading, no picture of a card leaves the car, and it needs no network to
scan — a rig with no signal all shift reads offers and shows verdicts exactly
as it does with one.

One thing does leave, once you set it up: `rpi/sync.py` copies the journal to a
machine at home on a timer, because a year of what the work paid living on one
SD card in a vehicle is the least durable arrangement in the system. That is
opt-in, it is the offers and the calibration and nothing else, and it goes to a
machine you own. See **Getting the offers off the car**.

This is the version worth building. A fixed mount is what makes the reading
reliable, and it removes the alignment problem that makes a hand-held camera
fiddly.

> The browser scanner (`scan.html`) is a **different, phone-based** experiment
> and is not part of this. It uses the browser's camera API, which cannot see a
> CSI camera — opening it on the Pi fails with `NotFoundError` no matter what
> permissions you grant, because there is no webcam to find. Everything below
> uses the camera directly instead.

## Where is what

This file is long because most of it is the story of what was measured, what
broke and what was refused, and those stories stay where they are. This
table and the contents list under it are here so that you can find a page
without searching for it (the navigation review, Dec 2026). A press count
starts from the full rig's driving panel (`live.html`) with nothing held. The
lite glass has nothing to touch, so its pages are opened from a phone on the
rig's Wi-Fi. `rpi/test_lint.py` fails if a page the rig serves has no row
here.

The parked pages (Offers, Shift, Map, Snaps) share one bar, in one order:
◂ Live · ▤ Offers · ◷ Shift · ⚑ Map · 📷 Snaps, less the page itself, plus
that page's own (Offers: ⌨ Type and ⤳ Route; Shift: ⤳ Route). Live and
Route are taken off where there is no scanner (the NucBox), Shift and Map on
lite (`pagebar.js`). From the panel the same four are also in the "…" sheet
on the status row: Targets, Shift, Snaps, Map.

| Page | What it answers | Who opens it, and where | Presses from the panel | Lite |
|---|---|---|---|---|
| `live.html`, the driving panel | Is this offer worth taking? What is in the car, and where does it go next? | The driver, on the car glass, while driving | 0: it is the panel | The glass shows `lite/lite.html` instead. `/live.html` is still served to a phone on the rig's Wi-Fi, for ▣ Set box |
| `live.html?route`, the route view | The panel's Map view, read-only (every POST is refused) | The driver's phone over the VPN, parked | 2: ▤ Offers, then ⤳ Route | Served, but lite shuts the NucBox and the shift page it links to |
| `journal.html`, the offers page | Every offer the rig kept, and what they add up to | The phone, parked; the panel when stopped; a laptop at home on the NucBox's copy | 1: ▤ Offers. It opens on the tab last picked in that browser | Kept: it is lite's offers log |
| ↳ Today tab (`#today`) | How tonight is going: the orders in the car (`#incar`, with Drop), the offers' $/hr spread, Close the shift, Targets | The phone, parked, at the end of the shift | 1, or 2 if another tab was open last. A tap on the panel's held line opens `#incar` in 1 | Kept, without Gold or the places report; the shift page is shut |
| ↳ Offers tab (`#offers`) | One offer: search, filter, sort, and open a row to see what was read and why | The phone, parked, to check a misread | 1 or 2 | Kept; the every-offer CSV is hidden |
| ↳ Money tab (`#money`) | What the app paid against what the card said; upload the earnings screenshots; the order records | The phone, parked, at the end of the night | 1 or 2 | The earnings upload is shut; the records and card-against-real stay |
| ↳ Strategy tab (`#strategy`) | Gold acceptance, where to draw the line, rides against deliveries, the $/mi and card-against-real tables | The phone or a laptop, weekly | 1 or 2 | Kept without Gold; the time-of-day and weekday cards are drawn here, since lite has no Trends |
| ↳ Runs tab (`#runs`) | Runs of scanning, second jobs taken with one in the car, restaurant waits | The phone or a laptop, parked | 1 or 2 | Kept |
| ↳ Trends tab (`#trends`) | When to drive and how it is changing; needs 7 days, 30 days or All pressed | A laptop at home, weekly | 1 or 2, plus a range press | Hidden |
| ↳ All (`#all`) | Every tab in one scroll, the old page (what the suites read) | Anyone who wants it all at once | 1 or 2 | Kept, without Trends |
| `shift.html`, Shift | Today's shift as `tools/shift_report.py` tells it: totals off the GPS log, each order's card against what it took, how each end was pinned | The phone, parked or waiting at a restaurant | 2: "…" then Shift, or ▤ Offers then ◷ Shift. Also ◷ Shift on the route view's bar | Shut |
| `map.html`, Map | Where the rig thinks a range of jobs went, with pins looked up from your own browser on a press; the 🍴 Restaurants layer and its rankings | The owner, parked or at home on a laptop | 2: "…" then Map, or ▤ Offers then ⚑ Map | Shut |
| `snaps.html`, Snaps | Every 📷 Snap the rig kept: open it, add a note, save it as one file | The phone, parked | 2: "…" then Snaps, or ▤ Offers then 📷 Snaps. Taking a snap is 1 (📷 Snap on the status row) | The list stays readable; taking a snap is refused |
| `index.html`, the keypad (⌨ Type) | What an offer pays an hour from pay, minutes and miles typed by hand; the ⚙︎ Targets sheet; ☰ History | A phone with no rig; on the rig, the panel when the camera cannot read | 1: ⌨ Type. 2 when the bar is full (▤ Offers, then ⌨ Type) | Kept at `/index.html` (`/` goes to the card), for the settings |
| `scan.html`, the phone's camera scanner | The same verdict, read by the phone's own browser camera (see SCANNING.md) | A phone with no rig. It cannot work on the Pi: the browser finds no webcam | None on the rig, on purpose: the keypad's 📷 Camera link shows only where there is no scanner | Served as in the full rig; lite does not use it |
| `lite/lite.html`, the lite card | The verdict on one big card, with nothing to touch | The lite rig's own display, from boot | 0 on a lite rig (`/` goes there). The full rig does not link it | It is lite's panel |
| `lite/waiting.html` | Nothing yet: the server is still starting | The lite display, at boot, opened from the checkout as a file | 0: it replaces itself with the card | Lite only |
| `/places/`, Places report (NucBox) | Where and when the good offers start, over weeks: Overview, What to take, Where & when, Record | The owner at home on a laptop, or the phone | 2 or 3: ▤ Offers, the Today, Strategy or Trends tab, then its link. It works only on the NucBox's copy; the rig answers 404 | Refused |

## Contents

Every section and the stories under it, in order. The deepest headings are
left out; each sits under the story above it.

- [Where is what](#where-is-what)
- [For whoever works on the code](#for-whoever-works-on-the-code)
- [Quickstart](#quickstart)
  - [Or run it from the web server](#or-run-it-from-the-web-server)
  - [Or as its own service](#or-as-its-own-service)
- [Why the fixed mount changes everything](#why-the-fixed-mount-changes-everything)
  - [...but a mount is not a clamp](#but-a-mount-is-not-a-clamp)
  - [The gate was watching the cabin](#the-gate-was-watching-the-cabin)
  - [The crop stopped chasing the card](#the-crop-stopped-chasing-the-card)
  - [The crop is loose on purpose](#the-crop-is-loose-on-purpose)
- [Where the speed comes from](#where-the-speed-comes-from)
- [Measured](#measured)
  - [While a card is up](#while-a-card-is-up)
  - [What the preflight can and cannot see](#what-the-preflight-can-and-cannot-see)
  - [Where the job goes, on the screen that decides](#where-the-job-goes-on-the-screen-that-decides)
  - [Marking one as taken, from the seat](#marking-one-as-taken-from-the-seat)
  - [Collecting the evidence for a tick the rig could make itself](#collecting-the-evidence-for-a-tick-the-rig-could-make-itself)
  - [...and what the shift adds up to](#and-what-the-shift-adds-up-to)
  - [Nothing the rig writes may become a commit](#nothing-the-rig-writes-may-become-a-commit)
  - [A verdict is only as fresh as its own clock](#a-verdict-is-only-as-fresh-as-its-own-clock)
  - [Keeping the engine](#keeping-the-engine)
  - [The read does not hold the camera](#the-read-does-not-hold-the-camera)
- [The phone does not have to fit in the frame](#the-phone-does-not-have-to-fit-in-the-frame)
  - [The number you aim by](#the-number-you-aim-by)
  - [...and the same mistake, one layer down](#and-the-same-mistake-one-layer-down)
- [Darkness and the wavy screen](#darkness-and-the-wavy-screen)
  - [A black screen is not read at all](#a-black-screen-is-not-read-at-all)
  - [Measure the screen, not the room](#measure-the-screen-not-the-room)
  - [Turning the phone's brightness up](#turning-the-phones-brightness-up)
- [When the phone is in dark mode](#when-the-phone-is-in-dark-mode)
- [Hardware setup](#hardware-setup)
- [Focus](#focus)
- [Aim the camera](#aim-the-camera)
  - [Landscape is the breakpoint, not 620 pixels](#landscape-is-the-breakpoint-not-620-pixels)
  - [The screen bolted to the dashboard](#the-screen-bolted-to-the-dashboard)
  - [The other three pages](#the-other-three-pages)
  - [Starting with the Pi](#starting-with-the-pi)
  - [Dark, but not flat](#dark-but-not-flat)
  - [A dim phone was being treated as an empty mount](#a-dim-phone-was-being-treated-as-an-empty-mount)
  - [Reading the phone *through* the live view](#reading-the-phone-through-the-live-view)
  - [Reading the live view](#reading-the-live-view)
  - [The rate you ask for is not the rate you get](#the-rate-you-ask-for-is-not-the-rate-you-get)
  - [How fast the live view actually is](#how-fast-the-live-view-actually-is)
  - [📷 Snap: keeping what the screen looked like, to share it](#-snap-keeping-what-the-screen-looked-like-to-share-it)
  - [🗺 Map bands: the map above each offer, kept for a study (experimental)](#-map-bands-the-map-above-each-offer-kept-for-a-study-experimental)
- [Calibrate](#calibrate)
- [Draw the box yourself](#draw-the-box-yourself)
  - [The headline is a *net* rate](#the-headline-is-a-net-rate)
  - [Both rates, on every screen that shows one](#both-rates-on-every-screen-that-shows-one)
  - [Picking a number](#picking-a-number)
  - [Picking the target, from your own offers](#picking-the-target-from-your-own-offers)
  - [A trip is not a break](#a-trip-is-not-a-break)
  - [Delivery cards, and where an offer went](#delivery-cards-and-where-an-offer-went)
  - [How well the three card shapes actually read](#how-well-the-three-card-shapes-actually-read)
  - [...and the rate is not the payout](#and-the-rate-is-not-the-payout)
  - [What went past unrecorded](#what-went-past-unrecorded)
  - [The drive tally](#the-drive-tally)
  - [When the reading cannot be true](#when-the-reading-cannot-be-true)
  - [A payout the reader saw and could not read](#a-payout-the-reader-saw-and-could-not-read)
- [Run](#run)
  - [Gain holds when the phone is away](#gain-holds-when-the-phone-is-away)
  - [The middle of the frame is the anchor](#the-middle-of-the-frame-is-the-anchor)
  - [Re-find, when it needed telling (removed)](#re-find-when-it-needed-telling-removed)
  - [When the corners get stuck](#when-the-corners-get-stuck)
- [Keeping the offers](#keeping-the-offers)
  - [One card, one offer](#one-card-one-offer)
  - [Which reading to believe](#which-reading-to-believe)
  - [The keypad had no test](#the-keypad-had-no-test)
  - [A leg is a leg because the card says so](#a-leg-is-a-leg-because-the-card-says-so)
  - [The line about waiting that switched the running cost off](#the-line-about-waiting-that-switched-the-running-cost-off)
  - [Keeping enough to answer the next question](#keeping-enough-to-answer-the-next-question)
  - [Both ends of the job, lost to a length check](#both-ends-of-the-job-lost-to-a-length-check)
  - [Two orders at once, and the question this rig can honestly answer](#two-orders-at-once-and-the-question-this-rig-can-honestly-answer)
  - [What 103 real offers said about mapping any of this](#what-103-real-offers-said-about-mapping-any-of-this)
  - [Two figures the phone wrote differently from the rig](#two-figures-the-phone-wrote-differently-from-the-rig)
  - [The rig invented two offers out of screens that were not offers](#the-rig-invented-two-offers-out-of-screens-that-were-not-offers)
  - [What a read really costs](#what-a-read-really-costs)
  - [A leg the window had, thrown away; a destination the card refused, invented](#a-leg-the-window-had-thrown-away-a-destination-the-card-refused-invented)
  - [A check that fired one run in four with nothing wrong](#a-check-that-fired-one-run-in-four-with-nothing-wrong)
  - [Searching near where the car actually was](#searching-near-where-the-car-actually-was)
  - [Asking the phone where it is](#asking-the-phone-where-it-is)
  - [Keeping the phone's position coming, and hearing when it stops](#keeping-the-phones-position-coming-and-hearing-when-it-stops)
  - [A USB receiver on the Pi](#a-usb-receiver-on-the-pi)
  - [A rig that was blind for a whole shift, and nothing said so](#a-rig-that-was-blind-for-a-whole-shift-and-nothing-said-so)
  - [A page nothing linked to, five buttons one press from dead, and a backup with a hole in it](#a-page-nothing-linked-to-five-buttons-one-press-from-dead-and-a-backup-with-a-hole-in-it)
  - [One limit written in two units, and the screen that hid the clock](#one-limit-written-in-two-units-and-the-screen-that-hid-the-clock)
  - [Six places the record disagreed with the screen](#six-places-the-record-disagreed-with-the-screen)
  - [Four checks that could not fail, one of them written that morning](#four-checks-that-could-not-fail-one-of-them-written-that-morning)
  - [A loss that read as a gain, next to the same figure written correctly](#a-loss-that-read-as-a-gain-next-to-the-same-figure-written-correctly)
  - [...and the other half of the pairing fix](#and-the-other-half-of-the-pairing-fix)
  - [A brute force run against the wrong flags](#a-brute-force-run-against-the-wrong-flags)
  - [Two ends the window kept and then threw away](#two-ends-the-window-kept-and-then-threw-away)
  - [The cap that deleted what it moved aside](#the-cap-that-deleted-what-it-moved-aside)
  - [A recovery that had never once fired](#a-recovery-that-had-never-once-fired)
  - [Two copies of the crop, and a multiplier that was never checked](#two-copies-of-the-crop-and-a-multiplier-that-was-never-checked)
  - [One bad byte, and the whole journal read as empty](#one-bad-byte-and-the-whole-journal-read-as-empty)
  - [Every pairing said the panel had advised taking it](#every-pairing-said-the-panel-had-advised-taking-it)
  - [A token the installer had just proved works, dropped by systemd](#a-token-the-installer-had-just-proved-works-dropped-by-systemd)
  - [A hole in the one file that cannot be rebuilt](#a-hole-in-the-one-file-that-cannot-be-rebuilt)
  - [The row that said it was refused and would not say why](#the-row-that-said-it-was-refused-and-would-not-say-why)
  - [104 offers, 2076 lines, and no check on the export](#104-offers-2076-lines-and-no-check-on-the-export)
  - [Four faults in a page built to find faults](#four-faults-in-a-page-built-to-find-faults)
  - [$220.80 an hour, on a card where every figure was right](#22080-an-hour-on-a-card-where-every-figure-was-right)
  - [The focus the shift was pinned at, and the frame it came from](#the-focus-the-shift-was-pinned-at-and-the-frame-it-came-from)
  - [A notice that told the driver to dim a phone in their pocket](#a-notice-that-told-the-driver-to-dim-a-phone-in-their-pocket)
  - [A button that said it had done something it refused to do](#a-button-that-said-it-had-done-something-it-refused-to-do)
  - [A suite that skipped two checks and said it passed](#a-suite-that-skipped-two-checks-and-said-it-passed)
  - [The distance that was on the card and thrown away](#the-distance-that-was-on-the-card-and-thrown-away)
  - [The fifty-dollar offer that was a fifty-cent chip](#the-fifty-dollar-offer-that-was-a-fifty-cent-chip)
  - [The red run that was nothing to do with the code](#the-red-run-that-was-nothing-to-do-with-the-code)
  - [Sized for the driving seat, and a column that ate its own frames](#sized-for-the-driving-seat-and-a-column-that-ate-its-own-frames)
  - [Six more the same review found, and what they had in common](#six-more-the-same-review-found-and-what-they-had-in-common)
  - [The stacking advice had never once run in the car](#the-stacking-advice-had-never-once-run-in-the-car)
  - [Letting the driver check the map, because the rig cannot](#letting-the-driver-check-the-map-because-the-rig-cannot)
  - [What holding a line costs, and the two rules that do not work](#what-holding-a-line-costs-and-the-two-rules-that-do-not-work)
  - [Where the money is, and the ranking that had to be thrown away](#where-the-money-is-and-the-ranking-that-had-to-be-thrown-away)
  - [The address the card will not show you until you have taken the job](#the-address-the-card-will-not-show-you-until-you-have-taken-the-job)
  - [A guard that could not fire, because the damage removed its own evidence](#a-guard-that-could-not-fire-because-the-damage-removed-its-own-evidence)
  - [The decimal point that belonged to a number it was no longer attached to](#the-decimal-point-that-belonged-to-a-number-it-was-no-longer-attached-to)
  - [Six invisible characters deciding whether a road is an offer](#six-invisible-characters-deciding-whether-a-road-is-an-offer)
  - [Does the second order END anywhere near the first?](#does-the-second-order-end-anywhere-near-the-first)
  - [A control that stopped being a control](#a-control-that-stopped-being-a-control)
  - [A fix that measured worse than the defect, and was not made](#a-fix-that-measured-worse-than-the-defect-and-was-not-made)
  - [The offer card still on the phone is not the destination](#the-offer-card-still-on-the-phone-is-not-the-destination)
  - [A shift driven to test the stacking advice was a test of nothing](#a-shift-driven-to-test-the-stacking-advice-was-a-test-of-nothing)
  - [The stack line said two things and could show neither](#the-stack-line-said-two-things-and-could-show-neither)
  - [Two ways the rig could go quiet and never come back](#two-ways-the-rig-could-go-quiet-and-never-come-back)
  - [The leg that lost its minutes, and took its distance with it](#the-leg-that-lost-its-minutes-and-took-its-distance-with-it)
  - [Two screens, one card, two answers](#two-screens-one-card-two-answers)
  - [One card, filed as five offers](#one-card-filed-as-five-offers)
  - [The distance check that ran before the distance arrived](#the-distance-check-that-ran-before-the-distance-arrived)
  - [The ACCEPT that was a road](#the-accept-that-was-a-road)
  - [A street name that read as an eighty-dollar offer](#a-street-name-that-read-as-an-eighty-dollar-offer)
  - [One payout, read as two numbers, filed as two offers](#one-payout-read-as-two-numbers-filed-as-two-offers)
  - [The ACCEPT that was made of a missing deduction](#the-accept-that-was-made-of-a-missing-deduction)
  - [A distance nobody could check](#a-distance-nobody-could-check)
  - [A guard a shorter trip walks under](#a-guard-a-shorter-trip-walks-under)
  - [The panel in the car did not hedge](#the-panel-in-the-car-did-not-hedge)
  - [The second look that could not happen](#the-second-look-that-could-not-happen)
  - [$816 an hour, on a card that said $1.36](#816-an-hour-on-a-card-that-said-136)
  - [A rate with no running cost taken off it](#a-rate-with-no-running-cost-taken-off-it)
  - [Three sentences on the offers page that were not true](#three-sentences-on-the-offers-page-that-were-not-true)
  - [Three files, and where they live](#three-files-and-where-they-live)
  - [Getting them off the car](#getting-them-off-the-car)
  - [On a mobile hotspot](#on-a-mobile-hotspot)
- [Tuning](#tuning)
- [One offer, several looks](#one-offer-several-looks)
- [Correctness](#correctness)
- [If something is wrong](#if-something-is-wrong)
  - [Reading the log](#reading-the-log)
- [Known limits](#known-limits)

## For whoever works on the code

Which file decides what, and which suite holds it. The shared rule is in
CLAUDE.md: the reader, the parsers and every money-safety rule are one copy
for the full rig and lite alike, and the two parsers change together, with
a case.

| What it decides | The file | The suites that hold it |
|---|---|---|
| What a card says: pay, minutes, miles, legs | `rpi/offer_parser.py` and `offer-parser.js`, twins over `tests/fixtures/cases.json` | `rpi/test_parser.py`, `tests/parser.test.js`, `tests/corpus.test.js`, `rpi/test_twin_parity.py` |
| The rate and the verdict against the target (`rate()`) | `rpi/offer_parser.py` | `rpi/test_parser.py`, `rpi/test_money.py`, `rpi/test_scan_pi.py` |
| Frame in, reading out: the motion gate, where to read, `money_is_clipped` | `rpi/pipeline.py` | `rpi/test_pipeline.py`, `rpi/test_money.py` |
| The live loop and the rescue rules: `unsure_payout`, re-telling a card | `rpi/scan_pi.py` | `rpi/test_scan_pi.py`, `rpi/test_loop.py` |
| One reading out of several frames; one card, one offer | `rpi/accumulate.py`, `rpi/journal.py` | `rpi/test_accumulate.py`, `rpi/test_repeats.py`, `rpi/test_journal.py` |
| Where the card and the phone are in the frame | `rpi/cardfind.py`, `rpi/cropbox.py`, `rpi/track.py`, `rpi/exposure.py` | `rpi/test_cardfind.py`, `rpi/test_cropbox.py`, `tests/crop.test.js`, `rpi/test_track.py`, `rpi/test_exposure.py` |
| What the card on the panel says (CHECK THE PHONE, raw $/hr and $/mi); display only | `card-words.js`, and its twin `rpi/card_words.py` over `tests/fixtures/card-words.json` | `rpi/test_dashboard.py`, `rpi/test_lite.py`, `rpi/test_card_words.py` |
| The order in the car and where it ends | `assemble.js` | `tests/assemble.test.js`, `rpi/test_stacking.py` |
| The target the offers argue for | `advice.js` | `tests/advice.test.js` |
| The Trends tab's figures | `trends.js` | `tests/trends.test.js` |
| What the app paid, off its earnings screenshots | `earnings.js` | `tests/earnings.test.js`, `rpi/test_earnings.py` |
| Both maps' deciding, the NucBox's street index and its restaurant map | `map-view.js`, `streets.js`, `food-areas.js`, `tools/food_index.py` | `tests/mapview.test.js`, `tests/streets.test.js`, `tests/foodareas.test.js`, `rpi/test_map.py` |
| Every page served and every `/api` answer; the journal on disk | `server.js` | `rpi/test_server.py`, `rpi/test_watchdog.py` |
| What lite shuts | `lite/lite.js` (server), `rpi/lite.py` (scanner) | `rpi/test_lite.py` |
| Lite's card with no browser (`KIOSK=lcd`): the stream followed, the card drawn and fitted, the framebuffer written, blacked on a stop | `rpi/lite_screen.py` | `rpi/test_lite_screen.py`, `tools/test_installers.py` |
| The parked pages' shared bar: one order, one name each, and what is taken off where | `pagebar.js`, the bars in `journal.html`, `shift.html`, `snaps.html`, `map.html` | `tests/pagebar.test.js`, `rpi/test_lite.py` |
| The offline shell: which pages a phone keeps | `sw.js` (`ASSETS`) | `tests/sw.test.js`, `rpi/test_scanjs.py` |
| When an open panel loads a new build | `build-watch.js` | `tests/buildstamp.test.js` |
| The keypad, and the phone's own scanner | `ui.js`, `scan.js` | `rpi/test_keypad.py`, `rpi/test_scanjs.py` |
| The GPS and the copy to the machine at home | `rpi/gps.py`, `rpi/sync.py` | `rpi/test_gps.py`, `rpi/test_sync.py` |
| What the shift adds up to (`shift.html`'s figures) | `tools/shift_report.py` | `tools/test_shift_report.py` |
| The places report: its figures, its tab groups (`GROUPS`), its old anchors | `tools/places_report.js`, `tools/report/render.js`, `tools/report/page.js`, `tools/strategy.js` | `tests/placesreport.test.js`, `tests/strategy.test.js` |
| The hourly and nightly updates | `tools/autoupdate.sh` | `tools/test_autoupdate.py` |

Which suite checks which page:

| Page | Suites |
|---|---|
| `live.html` (and `?route`) | `rpi/test_dashboard.py` (what it shows), `rpi/test_liveview.py` (the picture and its ids), `rpi/test_layout.py` (that it fits each panel), `rpi/test_stacking.py` |
| `journal.html` | `rpi/test_offerspage.py` (each tab and which sections it holds), `rpi/test_layout.py`, `tests/trends.test.js` |
| `shift.html` | `tools/test_shift_report.py`, `rpi/test_dashboard.py` |
| `map.html` | `rpi/test_map.py`, `rpi/test_layout.py` |
| `snaps.html` | `rpi/test_dashboard.py`, `rpi/test_server.py`, `rpi/test_layout.py` |
| `index.html` | `rpi/test_keypad.py`, `rpi/test_layout.py` |
| `scan.html` | `rpi/test_scanjs.py`, `rpi/test_layout.py` |
| `lite/lite.html`, `lite/waiting.html` | `rpi/test_lite.py` |
| `/places/` | `tests/placesreport.test.js` |
| Every page | `rpi/test_lint.py` (a row in the table above); `rpi/test_layout.py` holds the font floors on the pages in its `PAGES` |

`bash tools/test.sh` runs all of them; the full list, with what each one
counts, is under **Correctness**.

## Quickstart

```sh
sudo apt install -y python3-picamera2 python3-opencv tesseract-ocr espeak-ng
pip3 install pytesseract --break-system-packages

python3 rpi/autopilot.py --speak
```

That is the whole thing. The autopilot checks its dependencies, and if the rig
is not calibrated it serves the aiming preview on
`http://<this-pi>:8081/`, waits for the mount to be big enough and sharp enough
for several readings in a row, calibrates itself from that frame, and starts
scanning. Already calibrated, it goes straight to scanning. `--recalibrate`
starts over.

"That frame" is meant literally, and for a while it was not. Aiming proved six
frames in a row were big enough and sharp enough, and then calibration grabbed
*one more* frame and wrote the corners it found in that one, unchecked. The gap
between them is exactly where a hand comes off the bracket, the phone dims a
step, headlights swing across the dash, or the lens hunts once more. Unlike a
bad read, a bad calibration is permanent: it is the quad every read of the
shift gets cropped from, and the only thing the driver sees is `no offer on the
screen to test against`, which is also what a perfect calibration says when the
phone happens to be idle. Calibration now looks through six frames, keeps the
sharpest one that clears the same two floors aiming used, and if none of them
do, writes nothing and says which way it went wrong. A box you drew by hand is
never refused — it exists because the detector could not find the phone, so
sending you back to that phase is no kind of answer — but it still gets pinned
in the sharpest of the six rather than in whichever arrived first.

It prints what it is doing at each step:

```
[aim] not calibrated — open http://<this-pi>:8081/ and move the mount until green
[aim] card is 290 px, needs 450 — move the camera closer
[aim] good: 873 px, sharp 772
[calibrated] wrote config.json
[scanning] starting scanner
$10.61/hr PASS  (pay $7.09, 34 min, 3.6 mi)
```

**If it never gets past `[aim]`,** the detector cannot see your phone — a
reflection, a second lit screen, or no dark border to tell the screen from the
room. Open `/live.html`, press **▣ Set box** and drag a box around the offer
card: that calibrates the rig on what you drew and starts it scanning. See
[Draw the box yourself](#draw-the-box-yourself).

Only one process can hold the camera, which is why this is one process rather
than four scripts to run in the right order. The individual steps still exist —
`doctor.py`, `preview.py`, `calibrate.py`, `scan_pi.py` — for when you want to
poke at one of them, but stop the autopilot first.

**If the web server is running this project, the scanner is already going.**
Starting a second one by hand gets you a clear refusal rather than libcamera's
"Failed to acquire camera: Device or resource busy":

```
the camera is already in use by this project (pid 3559) ...
```

Stop the server's copy first (`SCANNER=0` in its environment, or stop the
service) if you want to drive the camera by hand.

### Or run it from the web server

If you already manage this project with a process supervisor that runs
`npm start`, the scanner can live there instead of in its own service — nothing
to configure, since a supervisor gives you no shell to configure it in. The
server runs the **autopilot**, so an uncalibrated Pi sets itself up rather than
waiting for you: `/live.html` shows the aiming numbers, turns into the verdict
once calibration succeeds, and the camera preview is on port 8081 meanwhile.

| | |
|---|---|
| `/live.html` | the verdict, full screen, updating live — with the camera view |
| `/api/status` | scanner state and the last read, as JSON |
| `/api/events` | server-sent events, one per read |
| `/api/frame.jpg` | the most recent camera view, refreshed every couple of seconds |

The scanner is restarted with a backoff if it dies, why it died appears in
`/api/status` as `scanner.error`, and the site keeps serving throughout.
`SCANNER=0` disables it, `SCANNER_SPEAK=0` keeps it silent.

`error` says only what went wrong with the process: it could not start, could
not be attached to, went quiet and was killed, or exited — `exited (1):
RuntimeError: …` with the last lines it printed to stderr when those were the
last thing it said, plain `exited (SIGKILL)` when it said nothing first. Its
stderr is kept separately as `scanner.stderr` and is not an error: a running
rig's stderr is mostly libraries talking. A 📷 Snap at 15:45 on 8 Oct has
`running: true` beside an `error` of "Error in boxClipToRectangle: box outside
rectangle Error in pixScanForForeground: invalid box" — leptonica, inside
tesseract, narrating a crop while the scanner went on reading — and the panel
shows `error` as the reason a scanner is not running, so a crash with nothing to
say would have been blamed on that. Both are cleared when the next process
starts. (Those two leptonica lines are not a box of the rig's past the image:
every crop the reader is handed is clamped first, `pipeline.clamp_box`, and the
reader is handed whole images. Measured on rendered cards, they come from
tesseract's own page layout under the second look's psm 4, over a crop whose
content is cut at its edge, and the read returns its text — AUDITS.md, "Leptonica's
'box outside rectangle' came back".)

It is also restarted if it stops working **without** dying. A CSI camera that
stops delivering frames leaves `capture_request()` blocked forever: the process
is up, systemd is content, `/api/status` still says `running: true`, the live
page keeps its green dot, and the loop never turns again — a rig that looks fine
and reads nothing for the rest of the night. The scan loop says "still here"
every four seconds whether or not it has read anything, so thirty seconds of
silence from a running scanner is now a `SIGKILL` and the same restart a crash
would get. `SCANNER_SILENT_MS` moves the window. `/api/status` carries a
`wedged` count and a `wedgedAt`, and neither is cleared by the restart: `error`
correctly goes back to null once the replacement is up, and these are what is
left to tell you whether tonight was the first time or the fourth.

The same silence, and the same count, cover two ways of being up and useless
that the camera driver does not block on: a read stuck past `READ_STUCK_S`, and
a camera that keeps handing over **the very same picture**. The scanner goes
quiet on purpose for either, once it has said why — in its log and as a
`restart` row in the journal, since the SIGKILL that follows leaves no stop
row — and the watchdog does the rest. A stall goes quiet at most once in ten
minutes (`STALL_AGAIN`): one inside that stays up, beating the stall to the
panel, and is not restarted until the ten minutes are out — a camera a restart
does not cure would otherwise be restarted all night. See *A rig that was blind
for a whole shift* below.

### The panel full screen at boot

```sh
sudo bash rpi/install-kiosk.sh          # live.html full screen on the car's display at every boot
sudo bash rpi/install-kiosk.sh off      # back to an ordinary desktop
```

An ordinary Chromium window gives the tab strip and the address bar 165 of a
1024x600 display's rows; full screen gives the phone's picture all 600. It runs
`lite/kiosk.sh` pointed at live.html, so the browser waits for the server, a
slow boot shows a page that retries, and a power cut puts no "restore pages?"
over the glass. Its own Chromium profile, so the desktop's ordinary browser
(the HTTP manager's tab) cannot swallow the full-screen flag. Desktop autologin
on and screen blanking off. To close it without a keyboard: ssh in and
`pkill -f uberscan-kiosk-profile`.

### Or as its own service

```sh
sudo bash rpi/install-service.sh                        # verdicts spoken aloud
sudo SPEAK=0 bash rpi/install-service.sh                # printed to the journal only
sudo ARGS="--keep-scans" bash rpi/install-service.sh    # flags for the scanner
journalctl -u uberscan -f                               # watch it work
```

The service **is** the web server: it runs `server.js`, which spawns the
autopilot exactly as `npm start` does, so a rig booted this way has the
driving screen, the offers page and the scanner from one unit. It used to run
the scanner alone, and a rig booted that way had a driving screen that could
never show a verdict — readings reach the panel only through the server that
spawned the scanner.

Use one or the other, not both — two processes cannot share the camera, and
two servers cannot share the port. Stop the service before `npm start` or any
of the `rpi/` scripts by hand: `sudo systemctl stop uberscan`.

The rig's services, then: `uberscan.service` (this), `uberscan-sync.timer`
(the copy, below), `uberscan-kiosk.service` on a lite rig without a desktop,
and **`uberscan-update.timer`**, the update — fetch the gated branch,
fast-forward, restart, check, roll back — tried every hour the Pi is on, since
a Pi in a car is off at night. It skips whenever a shift could be on (an order
held, an offer or reading in the last 90 minutes, a server up for less than
that, the car moving, a boot under half an hour old, the server not
answering), outside `UPDATE_HOURS` (not in the lunch or dinner rush), and after
one update until the next 4am turn. So it updates when the rig has been on,
quiet and still for the window — parked with the engine running, on a charger
at home — or never, if it never is; `git pull` and a restart by hand still
work as they always did:

```sh
sudo bash tools/install-autoupdate.sh rig    # README.md, "Updating itself"
bash tools/autoupdate.sh --status            # what the last run did
```

## Why the fixed mount changes everything

The phone-camera experiment kept losing the decimal point in `3.6 mi` — a
decimal is one or two pixels through a hand-held lens, and losing it turns a
$7.09 offer into negative earnings. On the Pi that failure mostly disappears,
because the geometry is known:

- the four corners of the phone screen are found at calibration, and **kept on
  the phone from then on** (see below);
- every frame is perspective-warped straight-on before OCR, so the text is
  square and evenly scaled instead of skewed;
- focus and exposure are pinned, so nothing hunts.

On the same test frame that defeated the handheld pipeline, the warped version
reads `3.6` unaided — the plausibility guard never has to fire. The guard is
still there as a backstop.

### ...but a mount is not a clamp

The corners are not used directly. The card is cropped as a *fraction* of
whatever they enclose, and that makes the whole thing sensitive to the phone
moving in a way that is easy to miss: slide the phone up until its top edge
leaves the frame, and the detected screen shrinks to the part still visible. The
same fraction now lands lower on the real screen, the crop walks off the payout,
and the scanner reports — perfectly confidently — that there is no offer, on a
screen with an offer on it.

One thing runs continuously to stop that, and one thing used to:

| | |
|---|---|
| **Corner tracking** (`track.py`) | The screen is re-found every 0.4s on the preview stream the motion gate already holds, which costs about a millisecond. A candidate must be the right **size and shape for the calibrated screen** — not for wherever the corners have got to, which is the distinction that matters, see below. Past that gate, a small correction is followed on the first check; a bigger move has to say the same thing five checks running, and is then either eased 35% of the way toward (if it is nearby) or taken whole (if it is not, which is a phone put back or a mount knocked). `--no-track` turns it off. |
| **Crop fitting** | There used to be a second mechanism here that moved the crop about looking for the card. It is gone — see below. |

### The gate was watching the cabin

The motion gate decides whether a frame is worth reading, and it is a mean
absolute difference over a thumbnail — of the **whole sensor frame**. The phone
is about a quarter of that. `scan_pi.py`'s own framing note says as much:
"the phone occupies perhaps a third of the frame: call it 160 pixels across"
of 480. Everything else is a dark cabin that does not change between frames, and
a mean divides the signal by all of it.

Measured on rendered cards mounted in a rendered cabin at 25%, 33% and 45% of
the frame, across blank-to-card and card-to-card transitions in both themes:

| | fires |
|---|---|
| over the whole frame, as shipped | **8 of 18** |
| over the phone window | **18 of 18** |

Every miss was in dark mode or a card-to-card swap. A card arriving on a
dark-mode phone at the documented framing scored **4.59 against a threshold of
6.0**.

The consequence is worse than a late read. A gate that does not fire leaves
`card_on_screen` false, and neither the resample burst nor the verify beat can
fire without it — so the card is not read late, **it is not read at all**. This
rig is driven at night: one recorded shift ran from half past eight in the
evening until half past two in the morning.

The fix is one argument. `quad_window` already existed for the exposure
measurement — it takes the preview frame, the calibrated quad in sensor
coordinates, and the scale between them — so the gate now takes the same scale
the tracker uses and measures the phone. Without a scale, or before a quad is
known, it is the whole frame exactly as before: an uncalibrated rig has no phone
to crop to, and the wide statistic is the honest one then.

Two things this does **not** claim. A payout swapped on an otherwise identical
card moves a few hundred pixels and no difference gate can see it — that is what
the verify beat is for, and asserting it would be asking the gate for something
it cannot do. And these are rendered cards in a rendered cabin; the structural
claim that a mean over the frame divides the phone's signal down does not depend
on the renders, but the magnitudes do.

The mutation that mattered was the third one. Removing the crop was caught by
`test_pipeline.py`; making the *loop* stop passing the scale was caught by
nothing, because a gate that works and a caller that never asks it are different
facts. `test_scan_pi.py` now records how the loop calls the gate. The fallback
needed a real quad to test, too: a synthetic quad centred in the frame clamps to
an empty box at 1:1 and `quad_window` hands back the whole image regardless, so
it could not tell a working fallback from a broken one. The rig's own calibrated
quad starts at x=564 of 2328, which at 1:1 on a 640-wide preview is a 76-pixel
strip down one edge — and the mutant scored 0.00 on it, which is `feed()` never
firing again.

### The crop stopped chasing the card

There used to be a whole machine here. The crop found itself: fit the box to
wherever the payout and the lines beneath it landed, widen it when reads
failed, tighten it when they worked, with agreement counting, settling times,
and a rule that a crop had to prove itself before it earned the right to sit
still. Every one of those rules was added to fix a real misbehaviour, and each
one did.

It still could not converge. A rig logged **sixteen crop moves in eighteen
minutes**, height going 0.70, 0.45, 0.70, 0.54, 0.74, 0.54, 0.71, 0.82, 0.92,
0.66, 0.46, 0.80, and spent the gaps reading whichever slice the last move had
chosen.

The interesting part is that nothing was malfunctioning. An UberX card and a
Shop & Deliver card are different heights. A two-leg card is taller than a
one-leg card. **Every one of those fits was correct for the card in front of
it, and wrong for the next one.** A crop learned from the last offer is a
memory of a card that is no longer on the screen, and no amount of hysteresis
fixes a design that is remembering the wrong thing.

So it is derived instead. Two things are known without learning anything:

- how much of the quad is card — measured per read, `card_share_of_quad`;
- that the card is aimed at the middle of the frame, because that is a thing a
  driver can actually do, and the one running this rig says they do.

That is enough to place a box (`centred_roi`), it costs nothing, and it is
right for the card *currently* in front of the camera rather than the last one.
It has the property the old machine could not have at any level of care: the
same mount produces the same box, every read, forever.

Across both card types, five card positions and mounts from 520px to 1450px of
screen width — **42/42 exact reads**, and the box is identical for an UberX
card and a Shop & Deliver card at every mount:

| screen in frame | card's share of the quad | crop |
|---|---|---|
| 520–760px (whole phone visible) | 0.50 | 0.70 |
| 900px | 0.52 | 0.72 |
| 1200px | 0.70 | 0.90 |
| 1450px | 0.84 | 1.00 — read whole |

**What was lost.** The old fitting could find a card the crop had slid off
entirely. Nothing can do that now, because nothing needs to: the crop cannot
slide off something it recomputes every read. What genuinely goes is the case where the
card is *not* near the middle — a phone mounted so the offer sits in a corner
now needs aiming rather than fixing itself. That is the trade, and it is the
one the driver asked for. (One thing does look for a card now, and it is not
this machine come back: a card box drawn by hand is the right height for the
card it was drawn round and too short for a taller one, so a read through it
that finds a journey and no payout may look above it for the card by its
shape — once, that read only, and saying so. See **A card taller than the
card box**, under ▣ Set box.)

The one guard that survives is `money_is_clipped`: a payout hard against the
cut edge of the crop is half a number, and half a number still reads as a
number — a `4.95` rating with its top shaved became a `$45.00` offer in
testing. There is nowhere better to re-fit to any more, so the answer is to
report nothing. A missed offer costs one fare; a phantom $45 one costs an hour
driving it. Nothing, but not silence: the reading carries `clipped`, and the
line under the verdict says `pay at the box edge — not trusted` rather than
that there is no offer on screen.

### The crop is loose on purpose

The box is the card's own height plus a fifth of the quad (`CROP_SLACK`), not
the card's height exactly. A tight crop looks efficient and is not: the card's
top edge moves with the service badge above the payout and with the card type,
and a crop that clips the payout does not degrade gracefully — it reports no
offer at all, or reads the rating underneath as one. Measured against cards
drawn anywhere from 0.34 to 0.58 down the screen, back when the crop was a
hand-set box:

| Crop | Exact reads | Lost the payout entirely |
|---|---|---|
| `[0.02, 0.48, 0.96, 0.50]` (tight) | 28/42 | **13** |
| **`[0.0, 0.40, 1.0, 0.60]`** | **42/42** | **0** |
| `[0.0, 0.30, 1.0, 0.70]` | 42/42 | 0, but slower and no better |

Where nothing was being clipped, the loose crop scored exactly the same as the
tight one for about 7ms. The slack costs almost nothing and the clipping costs
everything, which is why it errs generous — and why on a close mount, where the
card plus slack comes to more than the whole visible screen, the honest answer
is to read all of it.

One trap is worth naming, because it is invisible and it points the wrong way.
Text size in the finished image depends on the *warp height*, and if the warp
height were derived from the crop, widening the crop to stop it clipping the
payout would **shrink the text** — keeping more of the card and reading less of
it. The warp comes from how much of the quad the card is, which is a property
of the mount rather than of however much slack the box is carrying. For the
same reason `card_source_pixels` reports the height of the *card*, not of the
crop.

## Where the speed comes from

Not from tuning the OCR engine. From refusing to run it:

| | |
|---|---|
| **Motion gate** | A 640×480 luma stream answers "did anything change?" for ~1ms. The full read happens when the answer is yes — and, with no card up, at least every `IDLE_READ_S` (3 s; 6 s on lite) whatever the gate says, one frame, because a phone in a moving car never holds still enough for the gate to settle (the 12 Nov offer waited 66 s; AUDITS.md). So idle costs one read every 3 s, not nothing. |
| **Settle wait** | After a change, it waits for the picture to stop moving. Reading a frame mid-transition just wastes a read on motion blur. |
| **Warp to the screen** | Tesseract's cost scales with pixels. Feeding it a card instead of a 16MP frame is worth more than every other optimisation combined. |
| **Crop to the card** | The card is aimed at the middle of the frame, so the crop is the middle of the quad, sized to the card. On the rig's own health lines this is worth about **200ms of a 1100ms read** — real, but far less than the old self-fitting crop cost by wandering. |
| **Never look at the page upside down** | When a page scores badly, tesseract runs the whole thing a second time inverted, in case it was white-on-black. `preprocess()` hands it dark text on a light card every time, so that pass can never help — and it is charged exactly where it hurts, on the reads that fail. A map costs **282ms with it and 211 without**, a dark screen **199 against 154**. Half a shift's reads are of something that is not an offer, so over a realistic mix the median read goes **586ms → 438ms** with no change in what it reads. `-c tessedit_do_invert=0`. That "every time" is a promise `preprocess` now has to keep rather than assume — a phone in dark mode falsifies it, and [it turns the picture over](#when-the-phone-is-in-dark-mode) so the switch stays honest. |
| **Hand over a file, not an array** | pytesseract's array path routes the image through PIL, whose PNG encoder measured **93ms** — over a third of a read, spent compressing a picture tesseract immediately decompresses. An uncompressed PGM encodes in 0.1ms and reads identically: **262ms → 157ms**. It goes in `/dev/shm`, so the SD card is never in the hot path. Now only the fallback path: the kept engine is handed the array itself. |
| **Do not start tesseract at all** | Every read spawned a `tesseract`, and a fresh process re-loads and unpacks the LSTM model before it looks at a pixel — **81.8ms of a 129.1ms read, 63% of it**, paid again on each of the 4 (median) to 14 (worst) reads merged into one offer. The engine is now initialised once and kept: same `libtesseract.so.5` the binary wraps, already on the box as its dependency, so nothing is installed. Byte-identical output, checked row for row across light and dark cards at four mount distances in both page-segmentation modes. A whole read goes **187.1ms → 88.3ms**. See [Keeping the engine](#keeping-the-engine). |
| **Decide which way up from a histogram** | Whether a card is dark mode (`is_dark_mode`) is three order statistics of the crop — its 5th and 95th percentiles and its median — and numpy found them by partitioning all ~900×1000 pixels twice: **10–15ms of every read**, profiled stage by stage over rendered Uber, DoorDash and planner reads, the largest thing in a read after tesseract and about a tenth of a whole 93–141ms read (development box). Eight-bit pixels have 256 levels, so one histogram is the whole sorted order: **10.9ms → 1.7ms** a crop, with the same figures to the bit — numpy's own index and interpolation, checked against `np.percentile` and `np.median` over 3,147 pictures, every polarity the same. Not sampled, the way the dark-screen test is: inverting a light card destroys the reading. |
| **Read the rescue's next crop early** | When a read through a drawn box loses the payout, the card finder's read and the raised box's were each read after the one before. Each is started on a spare, niced core while the read before it runs, and used only where the chain would have read it: a DoorDash stops card's paired first read **407ms → 259ms** beside a stand-in camera loop that lost nothing, 1,076 rendered frames read the same to the letter. See [A card taller than the card box](#draw-the-box-yourself). |
| **Look in the middle first** | The screen is the biggest bright thing *that the middle of the frame is inside*, falling back to plain biggest. Size alone is a guess about the scene and it loses to a lit dashboard panel or a window at dusk; with a panel larger and brighter than the phone beside it, the old rule locked onto the panel and read nothing while this one reads the card. |
| **Track on the small stream** | Re-finding the corners uses the 640×480 luma the motion gate already has, not a shrunk-down sensor frame: **0.96ms against 6.98ms**, almost all of the difference being the shrinking. It also means tracking needs no full-resolution capture at all, so it keeps working at full rate while the scanner is otherwise idle. |
| **Confirm in parallel, not in series** | A verdict waits for two reads that agree, and that confirmation earns its keep: over rippling, soft, glared and dim frames, one read claiming a whole offer was **wrong 1 time in 36**, and two agreeing were wrong none. So the checking is not what gets shortened — the waiting is. The frame after the trigger is captured too and both are read at once, which measured **56% of the cost of two in a row** and halves the time to a verdict for exactly the same evidence. Requires `OMP_THREAD_LIMIT=1`, which scan_pi sets: unpinned, two tesseract instances fight over all four cores and the same pair took **46 seconds** against 435ms. `--no-parallel` goes back to one at a time. |
| **Stop when there is nothing left to learn** | Sampling continues after a card appears so a leg missed by one frame can be caught by the next — but it stops as soon as the reading is *whole* (a total, or both legs of a two-leg card) and two reads running agree. In a 30-frame run over one offer that is 2 reads instead of 9. What keeps sampling is the case that needs it: a single leg that is not a total, which is the shape of a card with a leg still missing. |
| **Do not hold the camera while reading** | The read ran inline, so for its ~1.4s the loop serviced no capture requests: the live view froze, and the tracker's 0.4s recheck — the thing that corrects the corners the *next* read will use — could not run either. It now runs on a thread, with the geometry frozen and handed over alongside the frames so a read is a pure function of the two. Measured with the read pinned at 1.2s, the worst gap between live-view frames goes **1220ms → 67ms**, and the second number does not contain the read at all: it is the loop's own slowest step, so it stays put as the read gets slower. `--no-thread` is the way back. See [The read does not hold the camera](#the-read-does-not-hold-the-camera). |

...and then one place where it is worth spending, in the opposite direction:

| | |
|---|---|
| **Read size** | The cropped card is scaled *up* to 900px before OCR. Tesseract is trained on scanned pages and wants roughly a 20px x-height; a healthy 420px card cropped out of a 900px screen arrives with eight lines of text on it and an x-height near 10px, squarely in the regime where it starts inventing digits. Interpolation adds no information, but it puts the strokes back on the grid the engine expects. |

## Measured

Two sweeps, on a desktop-class x86 container, using camera-simulated frames of
real offer cards.

**Read size is the accuracy lever.** Exact reads — all three of pay, minutes and
miles correct — over 36 synthesised frames spanning card sizes from 350 to 500
sensor pixels, three noise seeds, straight-on and tilted:

| Read size | Exact reads | OCR |
|---|---|---|
| as cropped (~450px) | 12/36 | 158ms |
| **scaled to 900px** | **29/36** | **257ms** |

Every one of the seven remaining failures is the detector declining to find the
screen at all on the smallest, most tilted frames — not a misread. Sharpening
and Otsu binarisation were tried here too and both made things markedly worse:
an unsharp mask eats the thin `$`, and Otsu closes up the small digits.

**Warp height is the speed lever**, median of repeated reads at a 900px read
size:

| Crop | Warp height | Pixels to OCR | OCR | Total | Result |
|---|---|---|---|---|---|
| whole screen | 1400 | 644×1400 | 162ms | 166ms | correct |
| whole screen | 900 | 414×900 | 134ms | 136ms | correct |
| whole screen | 700 | 414×900 | 133ms | 136ms | **fails** |
| card only | 1100 | 794×900 | 179ms | 183ms | correct |
| **card only** | **900** | **794×900** | **178ms** | **181ms** | **correct** |
| card only | 700 | 795×900 | 172ms | 176ms | correct |

Everything before the OCR call — warp, crop, scale, CLAHE, staging the file —
totals **2.7ms**, and parsing the text costs 0.3ms. There is nothing left to
optimise outside the engine itself; what is left is not calling it. (That held
until the dark-mode test arrived after it, which cost 10–15ms a read until it
was taken off a histogram — see the table above. Profiled again on 4 Nov, per
stage over rendered reads: tesseract 70–80% of a read, the warp and the
upscale 3–4ms each, CLAHE 1.5ms, the polarity 1.7ms, the parse under 1ms.)

Things tried here that did **not** help, so they are not in the code: an unsharp
mask (19/40, it eats the thin `$`), Otsu binarisation (25/40, it closes up the
small digits), a character whitelist (loses the distance entirely), `--psm 4`
and `--psm 11` (both slower, no more accurate), `tessedit_do_invert=0`, and
pinning `OMP_THREAD_LIMIT`. The last two are worth re-measuring on a Pi 4, where
the core count differs — `bench.py` is the way to check.

**A Pi 4 is slower than this — expect roughly 2–4×**, so budget ~0.4–0.8s per
read and a couple of seconds to a verdict two reads agree on. Against a 30–45
second offer window that is ample. Measure it yourself with `bench.py` rather
than trusting these numbers; that is what it is for — it sweeps both axes, and
the read-size rows are the ones worth reading first.

Between offers the cost is the motion gate plus corner tracking, measured
together at **0.6ms per frame** — the scanner is asleep almost all of the time,
which is the only reason a Pi 4 can do this at all.

### While a card is up

The motion gate cannot help here, and that is the expensive part. A *replacement*
offer redraws a few digits inside an otherwise identical card, which moves the
frame difference to 0.33 against a threshold of 6.0 — indistinguishable from
nothing happening. So the only way to know the verdict on screen still belongs
to the card in front of the driver is to look, on a timer.

That timer used to be a flat 2.5s. At ~1.4s a read on a Pi 4, that is **56% of
wall clock inside tesseract** for as long as an offer sits there. It also bought
almost nothing: the recording above spends seventy seconds re-reading a card
that says the same thing every time.

So the beat **backs off while nothing changes** — ×1.6 per identical read, up to
a ceiling — and snaps straight back to 2.5s the instant a reading differs or the
screen empties. The case the timer exists for costs exactly what it did before,
one beat; the case it was wasting on settles at about **12% duty instead of
56%**.

**The ceiling was set as that duty divided into what a read costs**, and it
moved when the read appeared to. It was 12s while a read was ~1.4s; keeping the
engine alive was thought to have roughly halved that — the owner's shift
recorded a median `ms` of 1517 before the change and it measured 2.12× end to
end, so 715ms was assumed — and 12% of a 715ms read is 6s. Same duty, half the
wait, and the table below said so.

**That 715ms never existed.** It was extrapolated from a speed-up seen on a
development machine. Measured over 272 real offers out of the owner's own
journal the median read is **1846ms** and the p90 is **3657ms**, so the duty at
a 6s ceiling is **31%**, not 12% — and it has been 31% for as long as the
ceiling has been 6s. The number was wrong; the rig was not.

| | read cost | ceiling | duty | worst case |
|---|---|---|---|---|
| a flat beat | ~1.4s | 2.5s | 56% | 2.5s |
| backing off, slow reader | ~1.4s | 12s | 12% | 12s |
| backing off, as assumed | ~0.75s | 6s | 12% | 6s |
| **backing off, as measured** | **1.85s** | **6s** | **31%** | **6s** |

**6s stays, on the other argument.** The wait is the thing being bought: a
replacement offer does not move the motion gate — 0.33 against a threshold of
6.0 — so the ceiling is exactly how long a driver can be looking at a verdict
belonging to the previous card. A third of a backed-off beat spent re-reading a
card that is not changing is a real cost on a Pi that is also drawing a
dashboard, and the lever is the ceiling; but every second added to it is a
second spent deciding on a card that has gone, and that is money. The trade
belongs to whoever drives the rig.

The ceiling is reached after two identical reads running (2.5 → 4.0 → 6.0)
rather than four. `READ_SECONDS` in scan_pi.py is where that cost is written
down; two constants are derived from it and one of them lives in another file,
which is how the last one went stale — and then this paragraph, the comment
beside `VERIFY_MAX`, and the one beside `STALE_MS` in live.html all went stale
the same way when the measured figure replaced the assumed one.

Not one of the CHECKS went stale with them, and that is the difference worth
keeping. `rpi/test_scan_pi.py` reads `READ_STALE_MS` and `STALE_MS` out of
live.html rather than copying them, and derives the healthy gap from
`VERIFY_MAX + READ_SECONDS_SLOW` rather than quoting a number — so correcting
the read cost moved every bound at once. Prose cannot do that. What prose can
do is name the constant instead of its value, which is what these three now
do.

### What the preflight can and cannot see

`doctor.py` is what a driver runs when the rig will not work, and it was silent
about the two states that are working-but-worse — the two that are invisible
from the outside precisely because the fallback is deliberate:

| | |
|---|---|
| **reading engine** | Whether the OCR runs in this process or spawns a `tesseract` per card. Both read identically and one is about twice as quick; the fallback is silent by design, so the only symptom is a `ms` column in the journal that is double what it should be, noticed months later. |
| **scratch space** | Whether `/dev/shm` is writable. On it, the live view and the OCR staging images cost nothing. Without it they go to the SD card at roughly **5GB an hour**, onto the one component in the rig that wears out, and nothing anywhere says so. |

Neither is blocking, and that is the point of adding them rather than the
detail. A rig spawning a process per card reads every card correctly; a rig
with no RAM disk still scans. Reporting either as a refusal to start would make
the report noise, and the whole value of a preflight is that its failures mean
something.

`test_doctor.py` holds it to that: it runs the real thing, checks every line is
marked `ok` or `FAIL` rather than printed into the void, compares both new
findings against the thing they claim to describe, and then forces the slow path
with `UBERSCAN_TESSERACT=binary` and asserts the report *changes* while the
blocking count and the exit code do not.

### Where the job goes, on the screen that decides

The scanner has sent `places` on every read since it learned to read a map, and
until now the only screens that painted it were the offers page and the CSV.
The driving screen — the one a driver is actually looking at while the timer
runs — was the one that could not tell them whether they recognise the job.

One line under the figures, ellipsised, dimmer than the numbers, and two places
joined with an arrow the way the offers page writes them so the two screens read
alike. It is what you scan to recognise a job rather than what you judge it by,
so it is never allowed to take room from the headline: an address runs to sixty
characters and this panel is read at arm's length in a moving car.

It clears when the card does. Left up, the last job's address reads as belonging
to whatever arrives next.

### Marking one as taken, from the seat

Whether the driver pressed Accept is the one fact the rig cannot see, and it
must never press it — so a driver saying so is the only way that fact ever
reaches the record. Until now saying so meant opening the offers page, finding
the row among the ones that scrolled past while driving, and pressing it there:
four deliberate actions with a bluetooth mouse, after the timer had started.

It is one button on the driving screen now, and the interesting part is what it
is named. `live.html` replaces its verdict on any reading that carries a
`ready`, and a phone showing the navigation screen produces exactly that — so
**by the time a driver has accepted, the card is already gone from the panel**.
A button saying "took it" would be marking something they can no longer see, and
on a screen where the previous offer's figures were still up a second ago, that
is a mismarked row rather than a missing one. So the scanner announces which
offer it just wrote — `{"offer": {"id", "pay", "minutes", "perHour"}}` — the
server holds it on `/api/status`, and the button carries the amount: **`Took
$8.04?`**, then **`✓ Took $8.04`**. It survives a reload and a dropped socket,
because the normal case is the driver looking at this screen *after* the card
has gone.

Three things it does not do:

- **It does not mark by the figures.** `{match: {pay, minutes, miles}}` is a
  rule that catches every offer paying that to the cent, and two genuinely
  different cards doing that inside one window is a case already in
  `test_repeats.py`. It marks by journal id.
- **It does not touch the phone.** Same rule as everything else here: the rig
  reads, it does not tap. The label is past tense for that reason — an
  imperative on a panel next to a live verdict can be read as doing something to
  the offer.
- **It does not announce once per read.** The card is re-read for as long as it
  sits on screen; the announcement is guarded so it goes out once per card. Left
  unguarded it is a message a second on the socket the driving screen watches
  for verdicts, and the suite fails on the count, not on the distinct ids —
  asserting only that the ids matched passes just as well when every read
  announces again.

Pressing it again unmarks it, which is a note of its own rather than a deletion.
That note is `accepted: null` — the tick taken back, which the fold in
`server.js` turns into no field at all — and not `false`, which is a PASS and
is written by one press only (Close the shift's Passed, below). Every press here
also names this screen, `via: "panel"`.
The mark belongs to the offer and not to the button: when a new card is
announced the button goes back to unmarked, so a mark left set cannot be
inherited by whatever arrives next — the same failure the address line avoids by
clearing.

The other route is after the shift, on the offers page, and it is one press a
row too: the ✓ on the folded row **is** the control — faint and outlined on a
row nobody has marked, solid green on one that is — and pressing it posts the
same `{id, accepted}` the old "I took this" button inside the opened row did,
with the same Undo, and `via: "offers"`. The ACCEPT chip narrows the list to the
cards the panel cleared (106 on the real week, carrying 24 of its 31 ticks), so a
pass down that list is the one way to add ticks that involves no inference at
all: the driver says so, and the rig writes nothing it was not told. It stays
off `live.html`, which is read at a glance.

**Close the shift** is the same idea turned round: instead of the driver finding
the rows they took, the page asks about the rows nobody has answered for. One
line at the top of the offers list — on the owner's week, *Close the shift ·
Sun, Sep 20 — 1 ticked, 0 passed, 6 still unlabelled · 185 more on 4 other
days* — opens into that day's ACCEPT and CLOSE CALL cards with no mark, newest
first, each with **Took** and **Passed**, posting `{id, accepted: true | false,
via: "review"}`. Passed is the one press that writes `false`, and
`Advice.ifCleared` reads it as a known pass: the card leaves the pile the line
kept is ranged over, so each answer narrows the range and none can widen it.
Pressing an answer again takes it back (`null`), and Undo restores exactly what
was there — for a card nobody had answered for, no answer, not a pass.

- **The shift is the offers list's own day**, `dayOf` on
  `Advice.DAY_STARTS_AT`, read out of the same grouping the day headers are
  drawn from. `Advice.runs` was the other candidate and breaks at every
  half-hour silence — the owner's Saturday is three runs.
- **It opens on the newest day and steps to any other in the window.** The
  4am line is where a newest-day-only review failed: Saturday ran 6:34pm to
  4:43am, scanning straight through 4am (a 14-minute gap, 3:53 to 4:07), so
  the newest day of that week is the 29 offers after 4am, and Saturday's 86
  unanswered cards — 45% of the 191 — could not be asked about from any
  window. So the folded line says how many more wait on other days, and two
  buttons under it name the day before and after with their own counts (*‹
  Sat, Sep 19 · 86 unlabelled*). The day stepped to is kept across the reload
  every answer causes. The newest day is the day of the newest row not stamped
  in the future, and it is also the latest day a step can reach, so a row from
  a wrong clock is never a shift to close. The line inside still prints the
  first and last card of the day it covers, so a tail shows as one.
- **Which cards is `Advice.labels`**, built on the same rule `ifCleared` mixes
  in (`clearedByPanel`), so "still unlabelled" summed over the window's days is
  the advice note's count of unanswered cards: 6 + 185 = 191 on the week.
  **"Ticked" is the day header's ✓**, through one function (`ticksIn`): it
  counted only the ticks on cleared cards and so said 5 where the header said
  ✓ 7 on Sun 13 Sep, the two PASS cards the driver took that day being the
  difference.
- **A card answered stays on the list** with its answer pressed until the page
  is left. The next card sliding into the place just pressed is how a second
  press lands on the wrong job.
- **The figures on a row wrap, and are never cut.** Each row's pay, minutes and
  miles run on one line that breaks between figures, not inside one; the place
  under them is the part that may end in an ellipsis. Under one ellipsis for the
  whole row, all six rows of the week's newest day lost their distance at
  360px, and four of the six showed "49." for 49.3 mi at 390px.
- **`via` names the surface**: one of `panel`, `offers`, `review`, refused
  with a 400 otherwise, absent on every mark written before it. Nothing folds
  it onto an offer and no figure reads which surface it names; it is there so
  the panel's ticks and the review's answers — two different samples — can be
  counted apart later. The fold reads one thing about it, its absence: a
  `false` with no `via` was written by a page from before Passed existed — the
  ✓ pressed again, the panel's Took pressed again, the offers page's Undo — and
  is folded as the take-back it was, not as a pass. A page loaded before an
  upgrade keeps writing those (live.html never reloads itself, and `sw.js`
  serves the cached copy first); read as passes, one such take-back took the
  card out of the review's list and out of `ifCleared`'s mix at once.

### Collecting the evidence for a tick the rig could make itself

The button above is one press, and it is still a press. Measured on the owner's
real week: **31 of 1,166 offers carry a tick**, and every earnings figure on
every screen — the takings line, the $/hr the advice is fitted to, the cost of
holding a line — divides by those 31. The record is not wrong, it is thin, and
it is thin in the one column nothing else can supply.

**The cheap way to thicken it does not work, and the owner's own ticks are what
prove it.** A quiet stretch in the record looks exactly like a driver out on a
job, `unexplained()` already counts those stretches, and listing the offer in
front of each one is a few lines away. Against the 31 known ticks, a silence of
thirty minutes — what the pages already use — catches **2** of them and fires on
8 offers that were not ticked; at its most generous, five minutes, it catches 17
and fires on 61. The threshold is not the problem. The app is: median stated
length of an accepted job is 29 minutes and the median gap to the next card
after one is **5.4 minutes**, because offers keep arriving through the whole
delivery. That is the stacking feature working as designed, and it is why
`Advice.stack` exists at all. A phone that goes on offering work cannot fall
silent to mark the start of a job.

What is left is the screen. After an accept the phone shows a navigation screen
— a turn instruction, a speed limit, "Deliver to <name>" — with **no payout and
no Accept button anywhere on it**. `an_offer` in `digest()` is already the test
that separates that from a card, and until now every one of those frames was
read, counted twice on the health line, and thrown away.

So one is now kept, as a `kind: "screen"` row alongside the marks, the rules and
the pairings:

```
after      the id of the card this screen followed
afterMs    how long after it was read
text       the reading, raw, line breaks and all, capped like any other
places     what the reader made of it, recorded rather than acted on
cardWasUp  whether a card was still on screen at the previous read
```

What decides whether a row is written:

- **Once per card, and at most twice.** A navigation screen sits in front of
  this camera for a whole delivery and is read every time the map moves.
  Unbounded, one job would append a few hundred rows of the same screen to a
  file that is only ever appended to. One row per card that reached the file —
  not per landed *row*, which is what the first version of this really did,
  since a card writes one row per reading that improves on the last plus a
  settled upgrade. On the owner's measured week that bound is about 1,166 rows
  and a third of a megabyte.
- **Inside three minutes of that card.** An accept happens inside the card's own
  countdown, so the screen after it is seconds away. The window is for the other
  case — a driver who stops scanning and comes back an hour later to a phone
  showing something — which would otherwise be filed against a card from an hour
  ago.
- **Not a clipped read.** `clipped` means the payout *was* found and was sitting
  flush against the top of the crop, and the reader answers that with an empty
  parse — a card with no payout in it, which no test of the parse can see
  through.
- **The raw reading, not the flattened one.** On these screens the LINE is the
  grammar. "Deliver to Daria I." is a line; the same words scattered through a
  flattened blob are not evidence of anything.
- **Not after a card the rig saw and never recorded.** A card needs two agreeing
  reads to lock and only a locked reading is written, so a card can be seen,
  counted in `saw`, and never reach the journal — which is the gap `saw` minus
  `kept` exists to measure. The slate is armed by a card *landing*, so without
  this the anchor is "the last card that landed" while the driver is looking at
  a different one: card A lands, card B is read once and never lands, the driver
  accepts **B**, and the screen after it is written against **A**. A pairing
  naming an offer they did not take, indistinguishable from a real one. Any
  payout that is not the armed card's now drops the slate, and the cost is a
  missing row instead of a wrong one.
- **Not the app's zone prompt, nor anything after it.** "Switch to this zone
  with peak pay!" has no payout once its `+$1.00/order` bonus is refused (see
  "A third screen" below), so it reaches this branch. It is not the screen
  after the card before it, and it ends that card's window the way a second
  card does: whatever the phone shows after the app's own prompt is not
  evidence about a card read before it. While the bonus read as a $1 payout it
  dropped the slate like any other payout; refused, it left the slate armed,
  and a navigation screen read after it was written `after:` the card before
  the prompt, which `rpi/test_loop.py` reproduces through `main()`. On the week
  that card was never the one taken: all five cards read just before the five
  prompts went unticked, and three were inside the three-minute window. So every read of a prompt drops the
  slate, whether or not it is written, and the prompt is written once as a
  `kind: "promo"` row with its own `at` rather than as a screen — one prompt in
  one place, which a detector can still pair with the card before it by time.

Two things it deliberately does **not** decide, and both were wrong in the first
version:

- **A merchant name does not make it a card.** The address hunt next door
  refuses any frame naming a place, on a measurement that says a navigation
  screen names none — *"it says `Dropoff <address> 12 min Start` and `places`
  comes back empty"*. That was measured on DoorDash. Uber's post-accept screen
  names its destination the way a card names a shop: `BCG Solvane / 1075
  Plumleigh St NE Ste 3800, Solvane, GA`. Reusing that test would have refused
  exactly the screens worth collecting, silently, and the corpus would have come
  back holding only the ones that read badly. The payout alone is the grammar,
  and what the frame named goes **onto the row**.
- **One glared frame of a card is labelled, not refused.** A card that loses its
  payout for a single frame reads as payout-free over a card, which is the
  positive class in the negative slot. Refusing such a frame was the first
  answer and it was worse: reads are driven by a motion gate, so the frame right
  after an accept is sometimes the only one, and refusing it loses the screen
  rather than mislabelling it. So it is written with `cardWasUp: true`, and the
  first frame with no card behind it supersedes it — two rows at most, sharing
  an id, separated by `seq`, which is the same convention every superseded
  reading in this file already uses.

**Nothing reads them, and nothing writes `accepted` from them.** That is the
whole discipline of this feature and it is not temporary caution. Nothing on
file says what one of these screens reads as through this camera, at night,
through a windscreen — so a recogniser written today would be a regex tuned to a
screenshot, deciding the one field every earnings figure is gated on. A wrong
tick is a taken job that never happened, in the file that cannot be rewritten.
The rows are collected, they sync to the NUC on their own, and what gets built
on them gets measured against ticks the driver made by hand first.

### ...and what the shift adds up to

Marking was write-only. A driver could put a fact into the record from the
driving screen and never see it come back: the figures that fact feeds live on
the offers page, which is the wrong screen to be on while driving.

One line on the status row now: **`· ✓ 3 for $61 net · $26/hr an offer · 9
offers · 1 set aside`**. Three things decided it. (It said "took 3" and "median
$26/hr" when this was written; the tick is the Took button's own glyph, because
the count is of marks and "took" read as the evening's takings, and the rate
names what it is the median of.)

The money leads. It used to read "9 offers · 1 set aside · took 3 · median
$26/hr", counts first, and the line is ellipsised from the right on a narrow
panel — so the two figures a driver is actually working towards were the two
most likely to be cut. What the taken jobs paid is net, and says `net` only
when a running cost was really taken off.

**Where.** Not inside the verdict card. That card has 20–50px of slack at
800×480, and the rules that fire when a notice shows already spend a line's
worth of it buying the headline room back — on one real shift that was 52 of 121
offers. Its overflow does not scroll either: `#verdict` centres its children with
plain `center`, so the excess clips off the *top* and the word ACCEPT goes first.
The status row is `auto` height and already holds one line, so a second item on
it is nearly free, and it outlives a card — which is the point. The address above
clears when the offer goes because it belongs to that offer. A shift does not.

**Who computes it.** The server, from `require('./advice.js')`. The alternative
was loading 25KB of advice engine onto a page that must start fast, or writing a
third copy of "a row worth counting" — and `advice.js:116` and `journal.html:480`
both record what happened the last time that rule existed twice: a duplicate that
never excluded hidden rows, masked for exactly as long as nobody asked the server
for them. `/api/today` takes `since` from the *browser*, for the same reason
`/api/journal` does: 4am is the boundary, and only the page knows what timezone
the car is in.

Every figure comes off one filtered set, which is the rule the offers page
learned the hard way. In particular **taken is counted first and accepted
second**: an offer marked as taken whose reading was partial is not in the taken
figure, because it is not in the median either. Taking `accepted` over the raw
window instead would put a bigger number on the driving screen than the offers
page shows for the same day.

There is deliberately no dollar total. `pay` is what the card offered, not what
was earned, and a gross sum beside a net median is the exact sentence the offers
page was corrected for.

**What it costs.** The first read of the journal after the server starts, or
after the file rolls, is a full parse — split, then a `JSON.parse` per line —
on the event loop that also drives the 12ms MJPEG tick and touches the file
telling the scanner somebody is watching. The live file runs to 64MB before it
rolls — at most about twelve weeks at 5.7MB a week (`journal.WEEK_BYTES`) — and
a third of that in real rows, 22.4MB and 12,766 rows of the replayed week, parses
in 64-223ms on the development container (48 runs), more on a Pi 4. The
150-265ms once quoted here was a 20MB file of fifty thousand short rows, about
400 bytes each against the real 1,752, so it was never a third of this file.
Every read after the first parses only the bytes appended since (`readJournal`
keeps its rows), so an ask right after the rig writes an offer measured
2.9-4.5ms median and 9.9ms worst — see below. The page's own timer asks every
three minutes, matching the budget `/api/journal/newest` already set for a
journal-reading GET, because a shift figure is not a number anybody watches
tick; the asks after a written offer are outside that budget, on that measured
cost. This paragraph used to justify the timer by the full parse alone, as if
every ask paid it, while the paragraph below gave the same request a cost of a
few milliseconds. The answer is cached against the journal's size and mtime —
append-only means size is monotonic where mtime granularity is not. The cache holds the finished
summary and never the parsed rows, which `latestPerOffer` writes `hidden` and
`accepted` onto.

Four states print words instead of a count, because in each of them a plausible
number would be a wrong one: the rig's clock has not been set (it has no RTC,
boots in 1970, and its unit is not ordered after time-sync — so it genuinely can
record offers before it knows what day it is); the journal could not be read,
which looks identical to a quiet day; the journal rolled past 64MB inside this
window, which also looks like a quiet day — tested on the roll's own age, since
`journal.py` rolls with `os.replace` and nothing ever removes the sibling, so
"a `.1` exists" is true forever after the first roll and would announce it every
quiet morning for years; and the endpoint is not there at all, which is what
a build one `git pull` behind does — as a *text/plain* 404, so `.json()` rejects
rather than returning a status to branch on. Offers stamped before the clock
was set can never fall inside a day window; the count of them is in the
response but deliberately not on the line, because it is true of every day
forever and a suffix that never clears would blame this shift for rows from
some past boot.

#### The two figures that would have disagreed

Adding a count beside the mark button made an existing fault visible and
introduced a second one, and both are the same failure: two figures forty pixels
apart, about the same act the driver just performed.

`tookState` was page-local and never seeded, so marking an offer and reloading
the panel offered to mark it again — while the count had already counted it. The
mark route now records `accepted` against the offer the driving screen is
holding, and the page seeds from it. And marking refetched nothing, so pressing
"took it" and watching the number beside it not move was the whole experience
until the next poll. So marking asks again off the timer.

This said marking was the only thing on the screen that changes the count, and
it never was: every card the rig saves is one more offer on the line. At 15:05
on 8 Oct the rig's own panel read `✓ 0 · 0 offers` under a $4.21 PASS whose row
had landed 27.6 seconds before (the 📷 Snap's `offerAgeMs`, 27566). The page now
also asks when the scanner's `{offer: …}` line arrives — `emit_offer`, sent once
`OfferLog.consider` has appended the row and closed the file — coalesced to one
request five seconds after the first such line, because a card sends another
for each later reading of it that lands reading differently (2.8 rows an offer
on the replayed week, up to ten for one card). Over the real week's landing
times, one line a card, that is 1,099 requests rather than 1,166 and never more
than nine in a minute. That is a floor: a card's later rows send lines too, and
the export keeps one time a card, so when those landed is not on file. Counted
over the 3,265 rows of the replay that measured `WEEK_BYTES`, which stamps each
frame of a card one read time after the one before, it is 1,416 requests rather
than 3,265 and never more than ten in a minute. After an append the journal is
read incrementally, and `/api/today` measured 2.9-3.1ms median and 6.4ms worst
on the replayed week, 4.2-4.5ms and 9.9ms on four of it (22.9MB), over two runs
of 60 appends each on the development container; the first read after the
server starts was 44-59ms and 161-198ms. Any request at all — a mark inside the
five seconds — answers the pending one, and a background tab asks when it is
next shown instead.

`test_dashboard.py` holds both: it asks whether the count moved, and — because
asserting a hidden line on a page that never got an answer proves nothing, since
it starts hidden — it puts figures on the panel first and then takes the endpoint
away.

#### What an adversarial review of it found

Six reviewers over the finished diff, each finding independently put to three
refuters. Twenty-one claims, and the ones that survived were all the same shape
— a figure that was *nearly* the offers page's figure:

- **Hidden rows were counted twice over.** `/api/journal` drops them before the
  offers page ever sees one, so a hidden row is in neither its count nor its
  set-aside figure. Here it was in *both*: counted as an offer, then rejected by
  `trustworthy` and reported as one the scanner had set aside. The driving
  screen read "6 offers · 2 set aside" where the offers page read "5 offers (1
  set aside)" for the same day — and blamed the reader for an exclusion the
  driver had made. Three of the six reviewers found this independently and one
  reproduced it against a running server.
- **`beforeClock` was an all-time tally on a line about today.** Removed from
  the line.
- **`rolled` announced a roll forever.** Five findings hit this one.
- **"waiting for the clock" was unreachable on the rig.** The panel's browser
  runs on the Pi, so an unset clock made `dayStart()` a 1970 moment, which the
  server refuses — correctly — and the line simply vanished with nothing said.
  The page now checks its own clock first; the server's answer still covers a
  phone with a good clock looking at a rig without one.
- **A hung fetch froze the figures for the shift**, and a mark landing during
  the slow poll was dropped and then repainted with the pre-mark count.
- **Two checks that could not fail.** `oneLine` compared a flex item's height to
  its container's, which is true of every flex item at every size. And seven
  existing mark-button checks had been re-parented under an unrelated `if`.

The `rolled` fix then failed its own new check, which is why it was written: the
flag depends on the sibling's mtime and on `since`, neither of which is the file
the cache is keyed on, so a roll that happened while `journal.jsonl` itself did
not change was served the previous answer's `false` — the one state it exists to
report, reported wrong. It is answered outside the cache now, like `clockSet`.

**Known limit:** the machine at home runs the same `server.js` and will answer
with its own journal, which the sync timer leaves up to eleven minutes behind.
The line sits directly beside "no Pi scanner on this machine", which is the
signal that it is a copy — but it is not suppressed there, and the figures are
the copy's. (Marks made there used to stay there; the timer's run now brings
them back — see the sync section.)

### Nothing the rig writes may become a commit

`rpi/.camera.lock` is written into the checkout and holds a pid, and nothing
ignored it — so `git add -A` on the Pi committed a working directory's worth of
state to a public remote. Adding the line is the fix; the interesting part is
that a hand-kept list is what let it happen, and checking the list found two
more.

Every one of these files is written through a temporary and renamed into place,
and the temporary names are not all `<name>.part`: the crop endpoint appends a
pid and a counter, so `.cropbox.json.4321.7.part`, because two drags landing
together must not interleave into one file. Named exactly, three of those were
committable. They are globs now.

`test_lint.py` derives the list from the code rather than keeping its own:
anything joined onto `rpi/` as a literal, plus handoff.py's fallback names, has
to be covered by `.gitignore` — including a `.part`, a pid-suffixed `.part` and
a `.tmp` for each. The next runtime file cannot be forgotten, because nothing
has to remember it.

### A verdict is only as fresh as its own clock

The driving screen seeds itself from `/api/status` so a tab that has just opened
is not blank until the next read, and the server sends the last reading again to
every socket that connects for the same reason. Both were adopted as if they had
just happened. Open the dashboard against a rig that stopped an hour ago and its
last ACCEPT was painted at full confidence: **12 seconds before it dimmed, 20
before anything said how old it was** — and every reconnect after that started
the clock over, for as long as the tab stayed open.

That is the confidently-wrong number this project's first rule is about, on the
one screen whose entire job is a verdict, arriving without anything going wrong.

The fix is that both now carry **how old they are**, not when they happened.
`/api/status` answers with `lastAgeMs` and `heardAgeMs`, the replayed reading is
marked `replay` and carries `ageMs`, and all four are computed on the sending
machine's own clock. Ages rather than timestamps for a reason this page already
had written down about `at`: a Pi has no real-time clock, it boots in 1970 and
jumps when the network arrives, so subtracting one machine's idea of now from
another's is how "12 seconds old" became "fifty-six years old" — and worse, how
a negative age never tripped the staleness test at all. A duration has no origin
to disagree about.

An age that is missing or negative is treated as older than the window rather
than newer: a verdict of unknown age is exactly the one not to vouch for.

### Keeping the engine

Everything above is about running tesseract less. This one is about the part of
each run that was not reading anything.

`pytesseract` spawns a `tesseract` process per call, and that process loads and
unpacks the LSTM model before it looks at a single pixel. Measured here by
timing a read of a blank 32×32 image — whatever that costs is what is spent
before there is anything to recognise:

| | |
|---|---|
| a real card | 129.1 ms |
| a blank 32×32 | 81.8 ms |
| **so, startup** | **63% of every read** |

And paid again on each of the 4 (median) to 14 (worst) reads that merge into one
stored offer. A whole read, end to end through `Scanner.read`:

| | spawned per read | engine kept |
|---|---|---|
| read | 187.1 ms | **88.3 ms** |
| of which OCR | 169.3 ms | 71.4 ms |

**Same engine, not a different one.** `libtesseract.so.5` is what the `tesseract`
binary is a thin wrapper around, and it is already on the box as that binary's
own dependency — nothing is installed, and the rig keeps the binary too. Same
traineddata, same `--oem 1`, same `tessedit_do_invert=0`, page-segmentation mode
set per call so the psm-4 retry shares the engine rather than building a second.

That "same" is the whole claim, so it is checked rather than asserted:
`test_tesseract.py` reads light and dark screens at four mount distances across
all three card layouts, in both modes, and compares the two paths' per-word
tables **row for row**. 24 of 24 identical, down to the confidence figures.

**One engine per thread**, because `look_many` reads two frames at once and a
`TessBaseAPI` cannot be shared. Each holds its own model: measured **+11.7MB**
for the first and +14.2MB for the second, which is the price of this — memory
for time.

That is also what made the paired read a memory leak, and it is worth writing
down because the mistake is invisible from either side on its own.
`look_many` built its `ThreadPoolExecutor` inside a `with` and shut it down at
the end of the call. Free when a read was a process; ruinous once the engine
belongs to the thread, because a fresh pair of threads per read is a fresh pair
of engines per read. Measured: **12 engines after six paired reads, RSS 151MB →
286MB**, climbing for as long as the shift lasted, on a box with no swap. The
pool now outlives the call:

| | spawned binary | engine kept |
|---|---|---|
| paired read | 194.3 ms | **100.6 ms** |
| engines after 21 of them | — | 2, RSS flat at 159MB |

Under that sits a plain ceiling, `MAX_ENGINES`. The pool is the fix; the ceiling
is there because the thing being guarded against is a Pi running out of memory
mid-shift, and the cost of hitting it by mistake is one slow read.

**Every way it can fail ends with the rig still reading.** A missing library, a
missing symbol, an init that returns non-zero, an exception mid-shift: any of
them and the read goes to the binary, permanently, with one line in the log. A
command line the shim does not fully understand — `--dpi`, a word list — is
handed over rather than guessed at, because silently dropping a flag would read
the card under settings nobody chose. `UBERSCAN_TESSERACT=binary` is the way
back without a code change.

*That paragraph described the intent and not the handler, in both directions.*
A failure inside the engine's constructor never reached the giving-up at all —
`engine = engines[key] = _Tesseract(...)` does not assign when the constructor
raises, so the `if engine is not None:` guard skipped it — and an init
returning non-zero therefore printed nothing, left the library live, and made
the rig re-attempt `TessBaseAPICreate` and the LSTM model load on **every read
for the rest of the shift** before running the binary anyway. Meanwhile the
comment inside that handler claimed a third policy — "this one is dead; the
next read builds a fresh one, twice in a row and the library is the problem" —
which nothing counted and nothing implemented, since one exception inside
`read()` already turned the library off for good. Both halves now do what this
paragraph says.

Two details worth knowing. `GetTSVText` is reached by its C++ symbol, since the
C wrapper does not export it; that is the one brittle thing here, it is looked
up at load, and its absence is simply another reason to use the binary. And the
library narrates to stderr — "Estimating resolution as 146" on every read —
which as a subprocess went to a pipe pytesseract discarded and in-process would
go to the rig's own log several times a second; `debug_file` sends it back where
it was.

`OMP_THREAD_LIMIT=1` moved from `scan_pi.main()` to `pipeline` at import for the
same reason all of this works: the engine is in this process now, and libgomp
reads the environment when it starts rather than when a subprocess is spawned.

**The "~1.4s a read on a Pi 4" figures elsewhere in this file predate this**, and
so do the arguments built on them — the verify beat's duty cycle, the case for
taking the read off the camera loop. They were measured with a process per read
and none of them has been re-measured on a Pi since. Both numbers here are off a
faster machine, so the honest thing to carry over is the ratio and not the
milliseconds: something close to half. A real shift's journal is the place to
check it, and it records `ms` on every row — the shift these figures were chased
with had a median of 1517ms.

### The read does not hold the camera

Cutting how *often* a read happens does nothing about what happens *during* one,
and that was the worse half. The read ran inline in the loop that holds the
camera, so for its whole duration no capture request was serviced: the live view
stopped, and it stopped hardest exactly when there was an offer on screen to look
at. It cost more than the picture — the tracker's 0.4s recheck could not run
either, and that recheck is what corrects the corners the *next* read will use.
The loop already knew, in a comment: a rig on record reached its verdict after
5.7 seconds and eight reads, seven of them of a rectangle that was being replaced.

The read now runs on a thread of its own and the loop keeps its camera. What
makes that safe is that the two halves were already separable:

* **`look_many(frames, now, geom)`** is the reading, and is a pure function of
  the frames and a frozen `Geometry` — the corners, the crop, the card's share
  of the quad, which way up the ink is. The geometry travels *with* the frames,
  because by the time a read finishes the tracker may well have eased the
  corners along, and a frame warped against corners measured after it was
  captured lands the crop where the card is not.
* **`settle(outs, geom)`** is everything the Scanner believes — the agreement
  counter, the measured card share, the dropped and recovered tallies — and it
  stays on the loop's thread, in frame order, exactly as before. So "two reads
  said the same thing" still means the same thing every run.

Measured through the real loop over a fake camera, with the read held at a fixed
1.2s, worst gap between live-view frames:

| | worst gap |
| --- | --- |
| read on the loop (`--no-thread`) | **1220ms** — the read, exactly |
| read beside it (default) | **67ms** — one and a half frames |

The point is not the ratio, it is that the second number **does not contain the
read at all**. It is the loop's own slowest step, so it stays where it is when
the read gets slower; on a Pi 4, where a read is ~1.4s rather than the ~200ms of
the machine these numbers came from, the first row grows and the second does not.

Two smaller things fell out of measuring it. One read at a time, always — two
would be four tesseract instances on four cores, the same mistake as an unpinned
`OMP_THREAD_LIMIT` and about as expensive — so a motion-gate trigger arriving
while the reader is busy is *remembered* rather than dropped; the gate fires once
per settling, and a dropped trigger is a card never read. And the live-view frame
is now written **before** the paired partner capture rather than after: waiting
for the next sensor frame and copying twelve megabytes of it is the longest thing
left on the loop, and that one reordering took the worst gap from 113ms to 67ms.

`--no-thread` puts the read back on the loop. Nothing needs it; it is there
because a threading change to the loop that holds the camera should ship with a
way back.

On the loop's side a finished read lands in `digest()`, which is a list of
named phases rather than one body: `price` (the merge, the rate, and the copy
the panel is shown), `destination` (what the screen says about where the job
ends, decided and not yet said), `screen_record`, `tell_screen` and
`whole_saw_offer` for every read, then, for a card-box read only, `settle`,
`tell_offer` and `keep`. Each is a closure in `main()` that names with
`nonlocal` the loop's state it writes. The loop calls `watch_camera`, `beat`,
`take_requests`, `follow_phone`, `adjust_gain` and `hand_over` the same way, and
keeps inline the part that decides whether this frame is read. The split moved
code and changed nothing it does: a replay of `main()` on a virtual clock gave
the same bytes before and after (AUDITS.md, under the reader).

Card height 900 with the card crop and a 900px read size is the recommended
starting point: near the floor for speed, with real margin before reading
collapses.

## The phone does not have to fit in the frame

It used to have to, and that was the wrong call. The reasoning was sound and the
conclusion was backwards, so it is worth writing down which part was which.

Too close is a real failure mode, and a silent one. The detector finds the
*visible* part of the screen, which is a perfectly good rectangle, so nothing
complains — but every measurement after it is taken against a screen that is not
the whole screen. A real rig logged corners at `y=0` and `y=1746` of a 1748-row
frame, spent an hour walking its crop into worse and worse places looking for
the payout, and took 1.4–2.0s a read doing it.

All of that was true, and all of it was one fault: **the crop was a fraction of
the detected quad**, so it only meant anything if the quad was the whole screen.
Refusing to run unless the whole screen was visible fixed the symptom by
outlawing the mount.

And that mount is the one you want. A phone is about 2.15 times taller than it
is wide, the frame is 4:3, so fitting all of it makes the *width* the constraint
and leaves the screen occupying under half the frame height — around 400px of
card, the floor, from a rig that had 870 before it backed off. Clipping the map
away is precisely what buys the resolution that makes the text readable.

So the crop is placed from the measured geometry instead — how much of the quad
is card, centred — which does not care how much of the screen is showing. On a
mount close enough to clip the map away that comes out at or near the whole
visible view, which is the right answer: there is nothing there but card.

Spill is now reported and not refused — aiming says *"the top of the screen is
out of frame, which is fine as long as the whole offer card is visible"*, and
that last clause is the whole rule. Point it at the card, get as close as you
like, and let the map go.

### The number you aim by

One thing did not survive the change unaltered. `card_source_pixels` measured
the card by taking the detected screen's height and multiplying by the card's
share of it — which stops meaning anything the moment the screen is taller than
the frame, because the height being measured is then the *frame's*. It
saturates: past that point, moving closer cannot make it go up.

Which would have been a fine bug to ship, since the reading sits at ~439px right
under the 450 "good" mark, and the fix for a number that will not go green is to
move closer, and moving closer does nothing. The advice above would have walked
you into a wall.

A clipped screen is measured *across* instead, where nothing is missing, using
the shortest aspect ratio phones come in (18:9 — real ones are 19.5:9 or 20:9,
so this errs low, which is the right way to err for a floor):

| screen width in frame | spill | reported | real card | verdict |
|---|---|---|---|---|
| 340px | — | 368 | 368 | too small |
| 400px | — | 433 | 433 | workable |
| 480px | top | 479 | 520 | good |
| 660px | top | 659 | 715 | good |
| 900px | top | 899 | 975 | good |

### ...and the same mistake, one layer down

`CARD_SHARE` is the card's share of a **whole screen**, 0.5. Half the file used
it as though it were the card's share of the **quad**, and those are the same
number only when the whole screen is in frame.

A rig logged corners spanning 1690 rows of a 1748-row frame with the top of the
phone off the edge. Its quad was 86% card. Treated as 50% card, every read
warped the screen to 1800px tall when 1120 would do:

| | warp | what the reader got |
|---|---|---|
| quad assumed 50% card | 1444×1800 (2.60MP) | 977×1023 — shrunk to fit the ceiling |
| quad measured at 80% card | 900×1121 (1.01MP) | 900×943 — not shrunk at all |

`card_share_of_quad` measures it instead of assuming, and `centred_roi` sizes
the crop from that measurement rather than from a guess.

**How much that is worth is worth being straight about**, because the obvious
story is wrong. The obvious story: `MAX_OCR_PIXELS` caps what tesseract is
handed, the scaling to reach that cap is uniform, so an oversized warp came out
with its text below the size the code had just decided it needed — and on a
narrow crop that would cost the payout.

It does not. Cropped short and wide at four different heights and read both
ways, the trimmed version got its card down to 650px and still read the payout
every time. And the cap it was trimming to buys less than it appears to:

| what the reader was handed | OCR |
|---|---|
| 1.83MP | 227ms |
| 0.93MP | 193ms |
| 0.76MP | 180ms |
| 0.46MP | 167ms |

Four times the pixels for 26% more time. Tesseract's cost is the recogniser
walking the text, not the image — so "linear in pixels" is folklore, sizing the
picture down is not where reads get faster, and neither is sizing it up where
they break. What the wrong `card_share` really cost was 1.6MP of warping per
read for nothing, and a crop floor that could not be set correctly because
nothing knew how big the card was.

**The camera view on `/live.html` is live while aiming**, so the page telling
you to move the mount also shows you the mount. That matters more since the
refusal above: aiming is now a state you can be held in, and being held there
with no picture is being asked to aim blind. Port 8081 still serves the same
overlay as a full-size MJPEG stream if you want it — but note that the address
to open is the Pi's, not `localhost`, since the phone you are holding while you
move the bracket is not the Pi.

## Darkness and the wavy screen

A phone display is not a lit object, it is a strobe. Backlights and OLED panels
dim by switching on and off — commonly in the 60/120/240/480 Hz family — and a
rolling shutter reads the sensor one row at a time, so different rows of one
frame catch different parts of that cycle. The result is horizontal bands that
drift down the picture, which looks like the screen rippling and gives the
reader a band of the card that is dark this frame and light the next.

The cure is arithmetic, not filtering: an exposure lasting a whole number of
flicker cycles collects the same light in every row, and the banding cancels
exactly. Simulating a rolling shutter against a square-wave-dimmed panel
(`test_exposure.py`, so this is checkable without a phone):

| Exposure | 60 Hz | 120 Hz | 240 Hz |
|---|---|---|---|
| 8333µs | **102** | 0.1 | 0.1 |
| 12000µs *(the old default)* | **56** | **8.2** | **3.4** |
| **16667µs** | **0.1** | **0.1** | **0.1** |
| 25000µs | **40** | 0.1 | 0.1 |

16667µs is one 60Hz cycle, two of 120 and four of 240, so it is quiet against
all of them — and it is 39% brighter than the 12000µs this used to run at, which
is the other half of the complaint. It is the default now, and calibration
measures the real thing anyway: it tries **every** candidate against the actual
phone — the daylight rungs included, since those are where a bright screen
pushes the rig at run time — and elects the quietest one long enough for a dark
car. What the rest of them scored is kept rather than narrated, as
`exposureLadder`; see below.

Brightness is then handled by **gain first, exposure only along a ladder this
screen measured quiet** — a phone dims itself, and a screen set up in daylight is
a much darker subject at 2am. Full auto-exposure is not the answer: it hunts on a
strobing emissive panel and would undo the flicker arithmetic the moment it
decided the picture was dim. `--gain` pins it; `--no-auto-gain` stops it moving.

There is only one quantity worth controlling, and it is not the gain: how bright
the picture comes out is gain **times** exposure and nothing else. So the loop
decides what that product should be and then buys it with the longest exposure it
can afford and the least gain — exposure up to the calibrated value is free, gain
is noise. Written the other way round, as a rule for gain plus a separate rule for
exposure plus interlocks to stop them fighting, every interlock existed because
the two had fought: worst of them, moving a rung changed the brightness by a
factor of two all by itself, so lengthening a card that was merely a little dark
blew it out, which shortened it straight back, for ever. With the product
controlled a rung change is paid for in gain and the picture does not move, so
that cycle cannot be written down.

Both show up in the health line — `screen brightness 190/205; banding 0.4; gain
2.1` — so "it looks dark" and "it looks wavy" can be confirmed with a number
rather than argued about. Which is how the next one was caught.

That brightness figure used to be measured on the image handed to the reader,
which has been through CLAHE and, on a dark-mode phone, inverted. Contrast
stretching lands any card near the target whatever the exposure did, and the
inversion makes it read **backwards**: a dark-mode card far too dark reported
241 against a target of 205. The one instrument for "the picture looks too
bright" was answering a different question from the one the exposure loop steers
by. It comes off the raw screen window now, at the same beat, so the log and the
controller are talking about the same picture.

### A black screen is not read at all

With the phone's screen off, the box holds nothing but the sensor's noise, and
tesseract finds a word in every speck of it: on 29 Oct each read of such a
screen took 16-25 s, against 1.5-2.6 s either side, and a card arriving waited
behind it. So before a crop is handed to the reader, its bright end is
measured (the 99.5th percentile, on every fourth pixel), and a crop under
`pipeline.DARK_SKIP_BELOW` (9 of 255) is not read. The bright end and not the
average, because a dark-mode card is dim on average but its text is bright: a
rendered dark-mode card with the box reading 4 has a bright end of 13 and
still reads; the dimmest real card on file is 23; the 29 Oct black screens
were 3-6. `pipeline.py` has the full measurement.

A skipped read is an empty read: no offer, no verdict, nothing changed. The
health line counts it as `N dark: not read` (the `seen` row as
`darkSkipped`), skipped reads are left out of its median read time, and the
log says `screen too dark to read: ...` at most once a minute. A ⌖ press is
never skipped: the driver asked, so the reader reads it however dark, and a
press over a black screen is answered the way any press that found nothing is.

### Measure the screen, not the room

A rig logged `card brightness 233/205 ... gain 8.00`, then `237/205 ... gain
6.78`, then `198/205 ... gain 8.00`. Over-exposed, and asking for more gain
anyway, while hunting against its own 8.0 ceiling.

The gain loop was measuring the whole frame. Most of that frame is dark car,
and it distorts the two numbers differently:

- **Brightness** takes the 90th percentile, which is a stand-in for "the bright
  part, not the surround". Stand-ins drift: how well it picks out the card
  depends on how much of the frame the card is.
- **Clipped fraction** has no stand-in at all. It is a share of whatever it is
  given, so the dark surround divides it directly. A card with a fifth of it
  blown out came to 9% of the frame against an 8% threshold — the guard that
  exists precisely to stop this barely fired.

The corners are known, so the light can be measured on the screen instead of on
the room, which is what both numbers meant in the first place. It matters
beyond exposure: gain is also what amplifies a panel's flicker, and the same
logs show `banding 19.9 (rippling)` and `28.4` at railed gain against `0.5`
when calibration measured it. Rippling fails reads, failed reads trigger
whole-screen searches, and a search costs a second read — so a diluted
brightness measurement shows up at the far end as the scanner being slow.

### Turning the phone's brightness up

One nudge of a phone's brightness slider used to end a shift, and every link in
the chain was individually reasonable.

The loop steers by `brightness`, which is the 90th percentile of the screen.
Past the clipping point that number **stops moving**: measured on the rig's own
test cards it reads 255.0 at 1.25x too bright and still 255.0 at 8x. So the
control could not tell a nudge from an eightfold and answered both with the same
18% step on a six-second beat — **36 seconds of blown-out card after a doubling,
48 after an eightfold**, against an offer that lives 30 to 45 seconds.

Then, with the gain on its floor, it shortened the exposure. The fallback ladder
was a constant in the source, and on a 60Hz panel — the commonest family, and the
one the 16667us default is chosen for — the rung below it is 8333us, half a
dimming cycle. Simulating a rolling shutter over a PWM backlight and scoring it
with the project's own `banding_score`, where 4.0 already means rippling:

|            | 60Hz | 120Hz | 240Hz | 480Hz |
|------------|-----:|------:|------:|------:|
| **8333us** | 128.8|   2.0 |   2.6 |   0.7 |
| **16667us**|   2.2|   1.3 |   1.4 |   0.5 |
| **20000us**|  40.5|  32.0 |   9.7 |   7.8 |
| **25000us**|  53.0|   2.8 |   1.3 |   0.7 |
| **33333us**|   2.5|   0.7 |   0.7 |   0.1 |

And then the trap closed. A rippling screen never settles — against the real
motion gate, 8333us on a 60Hz panel reads **75.2** where the settle threshold is
2.0 — and the exposure control was gated on the picture having settled. So the
branch that would have given the exposure back never ran again. `should_read`
needs the picture to settle too, so nothing was read either. Simulated end to
end on the real loop at twice the brightness: **wedged after 19 seconds, one read
in six minutes**, with the loop still saying "still here" every four seconds and
the live page showing a green dot.

Four changes, and the first is the one that matters:

* **The exposure control is not gated on the picture settling.** It never needed
  to be: a percentile and a count of full-well pixels do not care whether the
  frame is moving. The tracker's settled gate stays where it earns its keep.
* **The fallback ladder is measured, not assumed.** Calibration already scored
  every candidate on the driver's own phone and threw the numbers away into a
  prose sentence; they are kept now as `exposureLadder` in `config.json`, and
  the run loop will only ever step onto a rung that came back quiet. The
  daylight rungs are measured too — they were the ones the rig actually used and
  the only ones nobody had checked. A rig with no measured ladder keeps the old
  guess for the old emergency only, and says so at startup.
* **The cut is sized by search rather than by a constant.** It starts at the
  ordinary 18% and grows while the picture keeps coming back at full well, so a
  nudge costs one beat and an eightfold costs six, on a one-second beat while
  blown — because a blown card is unreadable anyway, so there is no offer being
  disturbed.
* **When there is nothing left to give, it says so.** On a 60Hz phone there is
  no quiet rung below the calibrated one, so the honest answer to a phone
  brighter than the camera can take is to hold the flicker-safe exposure, leave
  the card a little bright, and put *Phone screen too bright for the camera —
  turn its brightness down a notch* on the screen the driver is looking at. That
  is the only remedy that exists, and it belongs to them.

Measured on the same rig, before and after — seconds until the card is off the
rail, and until it is properly exposed again:

|              | 1.25x | 1.5x |  2x |  3x |  4x |  6x |  8x |
|--------------|------:|-----:|----:|----:|----:|----:|----:|
| **before**   |    6s |  12s | 36s | 24s | 42s | 30s | 48s |
| **off the rail** | 1s |  2s |  3s |  4s |  5s |  5s |  6s |
| **back on target** | 1s | 2s | 3s |  4s | 11s |  5s | 12s |

and at 2x and 3x on a 60Hz phone the rig now holds 16667us, keeps reading, and
asks the driver to turn the screen down after two seconds.

Two candidates also left `FLICKER_SAFE`. picamera2 defaults a video
configuration's frame duration to 33333us and an exposure cannot outlast its
frame, so 40000 and 50000 were requested during calibration, silently clamped to
33333, and whichever won was written to `config.json` as "measured against this
screen" naming a number the sensor never used. 33333us is already two whole 60Hz
cycles, and longer exposures buy motion smear on a card read from a moving car.

## When the phone is in dark mode

A phone set to dark mode — and a DoorDash card, which looks the same — breaks
two assumptions at once, in different places, and only one of them is the
obvious one.

**The reader could not read it.** Tesseract is run with
`tessedit_do_invert=0`, which switches off its own white-on-black retry. That
was a sound trade for as long as `preprocess()` handed it dark text on a light
card *every* time, and dark mode falsifies that silently: the reader returned
`Ee y Piece ek te | So | — — ee ee ne ee oo` and the offer was simply never
seen. So `preprocess` decides which way up the ink is and turns the picture over
when it has to, which keeps the promise the engine switch was made on.

Decided from the picture, not from a setting — a phone's theme follows the time
of day and nobody is going to tell the rig. The card is mostly background, so
its median *is* its background, and the question is which end of the card's own
range that sits at. Relative rather than absolute, because inverting a light
card does not degrade the reading, it destroys it, and a badly underexposed
light card is exactly what a fixed `median < 128` gets wrong: over twelve
renderings — both themes, windscreen glare, gain pushed, exposure starved,
half-cards — the relative test got 12 of 12 and the fixed one 11. Letting
tesseract do the flip instead also works and costs a whole second pass over
every dark page, 255ms against 359ms.

It holds its previous answer when a picture is too close to call. Real cards
never waver — all four in the corpus decided the same way over 60 noisy frames
each — but a picture that is genuinely half one thing and half the other flipped
16 times in 60, and the frames either side of a flip get *subtracted from one
another*. Two frames of one still picture judged opposite ways score **200.7**
on `banding_score` against 0.7 for two judged alike, where 4.0 already means
"rippling" — and the exposure is chosen by ranking candidates on exactly that
number, so a single flip during calibration condemns the right exposure and
writes another to `config.json` for the whole shift.

**The detector could not find it**, which is what made this look like a reading
fault rather than a locating one. The brightness search assumes the screen is
the bright object in a dim cabin. A dark-mode screen does not merely break that,
it *straddles* it: the map above the sheet renders around grey 44 and the sheet
itself around 19, so with a car interior anywhere between them no single
threshold can hold both halves of one screen. What came back was not "no
screen", which would at least have been honest — it was **the map**, at the full
width of the phone and 47% of its height, on every check, with the crop then
taken as a fraction of it. The reader was being handed a piece of a map.

So a second search asks how far each pixel is from the *cabin* — measured from
the frame's outer ring, since the card is aimed at the middle — rather than how
bright it is. Neither half of a dark screen looks like upholstery, so that one
holds both. It does not replace the brightness search: it needs the frame's edge
to actually be cabin, which stops being true on a very close mount, and it has
nothing to measure against on a windscreen that fills the frame.

Both run, and where they overlap the taller wins — but only if it is
*materially* taller **and** what it adds has writing on it.

Both halves of that rule were bought the hard way. Height alone cost accuracy on
every ordinary frame, because the difference mask carries a blur halo and
returns a box about 1% bigger than the brightness search's exact one. And height
plus materiality was still wrong, in the other direction: a phone sits in a
case, in a cradle, and a case is as unlike upholstery as a screen is — so the
difference search finds the *handset*, 25% taller than the screen, and won.
Detection went from 240x619 to 306x766 with every crop fraction downstream
measured off plastic. What separates a dark offer sheet from a phone case is not
size, it is that one has writing on it: measured over the disputed region,
eroded away from the seam so the boundary between the two answers is not what
gets measured, a case scores **0.000** whatever colour it or the upholstery is,
and a dark offer sheet scores **0.116 to 0.145**.

Measured over 16 cabin brightnesses × 4 cards, detection is right in 62 of 64.
The two misses are the cabin rendering at the same grey as the card itself — one
level wide, where no threshold can separate them and the behaviour is what it
already was. Reading is right in 16 of 16. Detection costs about 3ms more on the
thumbnail the tracker uses every 0.4s, on top of 9.6ms of which 6.3ms is the
resize that happens either way.

**Known limit:** a phone in a *white* case is detected as the case rather than
the screen. A white case against upholstery is the bright thing in the frame and
the screen is only a few levels above it, so the brightness search returns it —
and did long before any of this. Draw the box yourself if you have one.

## Hardware setup

**Sensor mode — the one setting that can quietly ruin framing.** `rpicam-hello
--list-cameras` on this module reports:

| Mode | Rate | Sensor window | Field of view |
|---|---|---|---|
| 1280×720 | 80fps | 2560×1440 crop | **cropped** |
| 1920×1080 | 60fps | 3840×2160 crop | **cropped** |
| **2328×1748** | **30fps** | full 4656×3496 | **full** — 2×2 binned |
| 3840×2160 | 18fps | 3840×2160 crop | **cropped** |
| 4656×3496 | 9fps | full 4656×3496 | **full** |

The small modes are *windows onto the sensor*, not scaled-down full frames.
Picking 1080p to "go faster" narrows the field of view and can push the phone
partly out of shot. Only 2328×1748 and 4656×3496 see everything, so those are
the only two `calibrate.py --mode` offers, and `scan_pi.py` pins the mode
explicitly rather than letting the size request choose one.

**Tuning files are per pipeline, not interchangeable.** Pi 5 uses `pisp`, Pi 4
and earlier use `vc4`, and a tuning written for one ISP does not describe the
other. The search order follows the machine's own pipeline, and the tuning is
only overridden when the pipeline's own file lacks autofocus and another has it
— otherwise libcamera's own choice stands.

**2328×1748 is the default and the right one.** 30fps is far more than this
needs, and 2×2 binning gives cleaner pixels in a dim car. Go to 4656×3496 only
if calibration says the card is too small — 9fps is still plenty, since offers
do not arrive sixty times a second.

**Framing.** Because 2328×1748 is binned, the card carries half the pixel
density the headline 16MP suggests. Two numbers matter, and they are not the
same: **380px** of card height is where reading measurably stops working, and
**450px** is where there is comfortable margin. Anything between is workable and
the tools say so rather than refusing. Below 380 no later upscaling recovers
detail the mount never caught.

**Camera.** The IMX519 needs its overlay enabled in `/boot/firmware/config.txt`:

```
camera_auto_detect=0
dtoverlay=imx519
```

Recent Raspberry Pi OS ships this overlay; if `libcamera-hello --list-cameras`
does not see the sensor, install Arducam's driver package for the module and
re-check. Reboot after editing.

**Mount.** The whole design assumes the camera cannot move relative to the
phone. Bolt both to the same bracket — not one to the dash and the other to a
vent. Any shift means re-running `calibrate.py`.

Aim for the phone screen filling most of the frame, square-on, at around 25cm
(the default `--lens 4.0` focuses there). Avoid a straight-on reflection of a
side window; a few degrees of tilt kills a specular glare without hurting the
warp.

**Phone.** Turn auto-brightness off and brightness up. Auto-brightness changes
exposure mid-offer, which is exactly what the pinned camera settings are trying
to avoid.

## Focus

The IMX519 has a motorised lens, and left alone it sits wherever it was, which
is usually blurry. Focus is decided once and then pinned, because a fixed mount
has nothing to track and a refocus mid-offer costs more than the read does:

**`rpicam-still --help` listing `--autofocus-mode` proves nothing.** Those flags
are compiled into rpicam-apps for every camera, so the help text reads the same
whether or not your sensor can focus. `python3 rpi/doctor.py` answers it
properly, by reading the tuning files themselves:

```
FAIL  autofocus available   none of 1 tuning file(s) for imx519 contain an AF algorithm
      fix: install Arducam's tuning for this module, then re-run...
      no AF  /usr/share/libcamera/ipa/rpi/vc4/imx519.json
```

If Arducam's tuning ends up somewhere non-standard, point straight at it:
`UBERSCAN_TUNING=/path/to/imx519.json`.

*The verdict is the LOADER's, not the listing's, and for a while it was not.*
The report shows every tuning file on the machine, including ones in another
ISP pipeline's directory, because "there is an autofocus tuning here and it is
for the wrong ISP" is precisely the diagnosis somebody needs — and the verdict
was built from that same wide list. On a Pi 4 with an autofocus tuning under
`rpi/pisp/` and none under `rpi/vc4/` it printed `ok  autofocus available` and
ended **All good.** over a lens libcamera will never move, while the rig's own
answer for the same machine was `supported: False`. Both now ask
`camera.focus_answer`, which is the restricted search plus the `UBERSCAN_TUNING`
override, and a stranded file is reported as one:

```
FAIL  autofocus available   an autofocus tuning exists but not in the pipeline
                            this machine runs (.../rpi/pisp/imx519.json) —
                            libcamera will not load it, and handing it over
                            registers no cameras at all
      no AF  /usr/share/libcamera/ipa/rpi/vc4/imx519.json
      AF     /usr/share/libcamera/ipa/rpi/pisp/imx519.json   (not loaded here)
```

**Autofocus may not exist even though the control does.** libcamera
advertises `AfMode` for this sensor, but Raspberry Pi's stock `imx519.json`
tuning contains no autofocus *algorithm*, so setting it logs

```
WARN IPARPI ipa_base.cpp:797 Could not set AF_MODE - no AF algorithm
```

and the lens never moves — manual `LensPosition` included, since the same
algorithm applies it. The code now reads the tuning file rather than trusting
the control list: it loads an autofocus-capable tuning if one is installed, and
otherwise says so instead of pretending. To get autofocus, install Arducam's
tuning for the module; without it, focus the lens by hand using the sharpness
number in the preview, which works either way.

- `preview.py` runs **continuous autofocus** while you aim (when the tuning
  supports it), and overlays both a sharpness score and the lens position;
- `calibrate.py` runs one autofocus cycle and records that position in
  `config.json`;
- `scan_pi.py` pins the recorded position at startup.

So a blurry feed means either you have not calibrated since moving the mount, or
autofocus never ran. The preview overlay says which: it prints `focus NNN` and
marks the frame `BLURRY` below the usable threshold. A sharp card scores in the
hundreds; a visibly soft one scores under twenty.

`--lens 4.0` on either script pins focus manually instead, in dioptres — 4.0 is
25cm, 3.0 is 33cm, 2.0 is 50cm.

## Aim the camera

A CSI camera is invisible to browsers, so `scan.html` will never show this feed —
open it in Chromium on the Pi and you get `NotFoundError`, because there is no
V4L2 webcam to find. Use this instead:

```sh
python3 rpi/preview.py        # then open http://<pi>:8081/ on the phone
```

It streams the frame with the detected phone screen outlined and the number that
decides whether any of this works: how many real sensor pixels tall the offer
card is. Green means the mount is close enough, red means no amount of tuning
later will save it. Move the bracket until it goes green, then calibrate.

`--save shot.png` writes one annotated frame instead of serving, and
`--image f.png` runs the same overlay on a still, which is how it is tested
off-Pi.

### Landscape is the breakpoint, not 620 pixels

The across-the-screen layout used to be behind
`(orientation: landscape) and (max-height: 620px)`, and the height term was a
mistake that took a while to surface. It was written when the only landscape
targets were an 800x480 touchscreen and a 1024x600 HDMI panel; every larger one
silently missed it. A **1280x800 panel — a tablet on its side, which is what
this rig ended up bolted to — is landscape and 800px tall, so it missed by 180
pixels and got the phone design**. Measured there: a 460px column down the
middle of a 1280px screen, the readout stacked above the picture instead of
beside it, the verdict pushed **221px off the top of the glass**, and the page
819px tall in 800px of screen.

One thing that widening it broke, and which the same suite then caught: the
across-the-screen layout deliberately lifts the shared `max-width: 480px` so
the charts and the log rows can use the panel, and the log page had never met a
desktop-sized window before. Body text ran **1892px wide on a 1920 screen** —
around two hundred characters a line — and 1252px on the 1280 panel. The bars
keep the width, because a bar is read by length rather than by reading along
it; the sentences are capped at 72 characters and the page at 1180px.

It is bare `(orientation: landscape)` now. That says exactly what it means —
this screen is wider than it is tall, so lay the page out across it — and there
is no size of landscape screen for which the answer is different. The
`max-height: 380px` block stays as an extra squeeze inside it for the 3.5"
hat. `rpi/test_layout.py` renders every page at 1280x800 and 1024x768 as well
as the small panels, and holds every stylesheet to the same two conditions.

The verdict also takes the height of the column it is in rather than only the
height of its own words, on the driving screen as well as the keypad — at
1280x800 it was 352px of a 788px column with the rest black, which is the
complaint that started all of this, one screen along.

### The screen bolted to the dashboard

Every layout in this project assumes a phone: tall, narrow, held about 30cm from
the eye. The rig's own panel is the opposite — wide, short, and sitting where a
driver can reach it without leaning, call it 60cm. So `live.html` turns itself
into two columns on a landscape screen under 620px tall: the verdict beside the
camera view, with the connection line and the controls across the bottom.

It had never once done that. `#viewWrap` carried `grid-column: 2` but was nested
one level inside `.live`, and a grid places its own children and nobody else's —
so the property applied to nothing. Rendered at 800x480 and measured: two columns
of 431px and 345px, the verdict drawn at 431px instead of 784px, the camera view
stacked underneath it in the same column, **43% of the glass black**, and the page
768px tall in 480px of screen so the bar of controls fell off the bottom.

It survived because it is invisible without a camera. With no frame the
`:has(.gone)` rule collapses the grid to one column and the page looks right,
which is the state every development machine is in. There is a structural check
for it now, in `test_liveview.py`: every id the dashboard block gives a
`grid-column` to has to be a direct child of the grid that places it.

A 1024x600 panel — the common 7" HDMI one — missed the breakpoint by 40px and got
the phone layout instead: a 480px column down the middle of a 1024px screen, and
the headline rate scrolled off the top. The breakpoint is 620px now, in both
files, and the two files are checked to agree, because half a page in one design
and half in the other is worse than either.

The type was the other half of the complaint. Same pixel density as a phone at
twice the distance means every letter subtends half the angle, and the small
things were all literal pixel values that the breakpoint could not reach —
11px on the labels under the figures, 12.5px on the working line, 13px on the
four buttons. They are 15-17px on a dashboard panel now, and the headline rate is
sized against the panel's height as well as its width, so a 1024x600 screen
spends its extra room on the one number it exists for: 92px before, 140px now.

### The other three pages

`live.html` was the one that got measured; the other three were not, and every
fault above had a twin somewhere else. Each of the four is now rendered at
800x480, 1024x600, 480x320 and on a phone, and what comes out is checked rather
than looked at — `test_layout.py`.

**The keypad wasted half the panel.** Its verdict already spanned the full
height of the left-hand column and declined it: 175px of card in a 468px column,
so 40% of an 800x480 screen was flat black and 45% of a 1024x600 one. The
headline rate is what that height is for. It is 88px now instead of 60, and the
row of controls runs the width of the screen instead of the right-hand third —
which was the only way five labels fit in it without wrapping or being cut off
mid-word.

**...and scrolled sideways on a phone.** `grid-auto-columns: 1fr` is
`minmax(auto, 1fr)`, and that `auto` floor is the longest word in the button.
Five of them — Targets, History, Offers, Live, Camera — floored the row at 408px
on a 390px screen, so the whole page laid out 408px wide. A page that scrolls
down is a nuisance; a page that scrolls sideways is one where the controls are
off the edge of the glass. On a 3.5" panel the same bar wrapped to three rows
and pushed the page 445px into 320px of screen.

**The scanner drew its controls on top of its own status line.** `.scanbar`
declared five columns for six buttons. The sixth flowed onto an implicit second
row, and that row lands exactly where `#statusline` sits — so the one line that
says *why* nothing is being read ("loading reader…", "searching…", "read
failed") was printed underneath a button at every size this rig ships on. It is
`grid-auto-flow: column` now, which cannot go out of step with the markup, and
the layers are checked for overlap rather than counted by hand. Its buttons also
never had the 44px floor the rest of the project defends: they were 43px on a
phone and 37px on a panel.

**A message and a state shared a class name, again.** `scan.css` declared a bare
`.warn` for the notice box inside the verdict. Nothing on any page carries
`class="warn"` — the box is `class="notice"` — so the only element that rule
ever matched was `.verdict.warn`, the CLOSE CALL panel itself, which came out a
different shape from the other three verdicts. `styles.css` documents this exact
trap a few lines above its own `.notice`.

**And the font was never the one anybody thought.** The stack led with
`-apple-system, BlinkMacSystemFont, "Segoe UI", Roboto`, none of which exists on
Raspberry Pi OS. Measured in the rig's own browser by drawing the same string in
each family: all four came back identical to a family that was never installed,
so the whole stack fell through to `system-ui`, which there is DejaVu Sans — the
widest face on the machine. The same sentence measures 339px in it against 300px
in Liberation Sans and 268px in the browser's own default, and every width in
the file was budgeted against a phone's narrower face. That is most of why
labels that sit on one line on the phone wrap on the panel. `Piboto` — Raspberry
Pi OS's own UI font — and `Noto Sans` are named ahead of the generic now. A
phone never sees them; the four names above still win there.

The offer log got the same treatment as the live view had: it was rendering at
9.5, 10 and 11 pixels — the day headers, the time each offer came in, the rate
before costs, the count beside every bar, and the sentence explaining why a row
was set aside. Those sizes live in that page's own `<style>` block, which loads
after the shared stylesheet and so beat anything set for them there.

### Starting with the Pi

`rpi/install-service.sh` writes a systemd unit. Two things were wrong with it
for as long as it existed, and neither could have been noticed by running
anything.

It started `scan_pi.py`, which is the scanner and nothing else: it reads
`rpi/config.json` and begins. On a rig that has never been calibrated there is
no config, so it exits at once — and the unit restarts on failure, so the
result was a service respawning every five seconds forever behind a blank live
view. The script printed a warning about that instead of avoiding it.
Everything else in the project goes through `autopilot.py`, which checks the
camera, serves the aiming preview until the mount is good, calibrates the
moment the frame holds steady, and then `exec`s the scanner in its own place so
there is still one process for systemd to stop. It runs that now.

And `StartLimitIntervalSec=0` sat in `[Service]`. systemd moved it to `[Unit]`
in v230 and does not error on the old placement: it logs `Unknown key name` and
carries on with the default, so the line meant to stop the unit giving up was
being silently dropped. Five starts inside ten seconds and it would have
stopped trying for good — on the one machine with nobody watching it.

`rpi/test_service.py` runs the installer against a temporary root with `id` and
`systemctl` shadowed, and reads back what it wrote: which script is started,
that the script exists, which section each key landed in, and that the paths
are baked in from wherever the script was run.

### Dark, but not flat

The palette is dark on purpose: this is looked at through a windscreen at
night, and a light panel in a dark car is a lamp pointed at the driver. What
was wrong was never the darkness — it was the *steps* between the darks.

Measured as WCAG computes it, against the background:

| | before | now |
|---|---|---|
| a card or a key, as a shape | **1.11:1** | 1.55:1 |
| its border, against the card | **1.31:1** | 2.3:1 |
| the labels under every figure | 7.27:1 | 8.94:1 |
| the word ACCEPT, on its green | **3.55:1** | 4.34:1 |
| the words CLOSE CALL, on amber | **4.30:1** | 4.67:1 |

1.11:1 means the boxes were not boxes. Every key on the pad, every card in the
log and every button in the bottom bar was filled with a colour a ninth of a
step from the page behind it, and turned up in daylight they washed into one
flat rectangle. The background is untouched; everything drawn on top of it
moved up.

Green saturates before it reaches 4.5:1 against the green it sits on — there is
no lighter green that is still green, and darkening the panel would break the
brightest-to-darkest ladder that carries the verdict for a driver who cannot
separate red from green. So the label is instead never drawn below 18px bold,
which is where the standard asks 3:1 rather than 4.5:1, and 4.34 clears that
with room. Amber had headroom and took it.

None of this is eyeballed: `rpi/test_layout.py` computes every ratio from
`styles.css` and fails below the floor, and checks the four verdict panels
still run brightest to darkest.

### A dim phone was being treated as an empty mount

The complaint was "some conditions make the video feed very dim". The cause is
one word in a conditional.

`LIT_ENOUGH` is a brightness below which the window probably holds no lit
screen — the dark inside of a car rather than a phone. Its own comment says it
is "used only as a backstop for when nothing is tracking the screen, since a
caller that knows the phone is missing says so outright". The code did not do
that. The branch read `has_screen and bright >= LIT_ENOUGH`, so a tracker
locked onto a phone still lost the argument to a constant, and any screen
reading under 20 took the empty-mount path: lengthen to the longest exposure,
then stop.

Measured, on a screen reading 4: the gain sat at its starting 1.5 for ever,
with **5.3x of headroom untouched**, and the picture stayed dark. The claim in
that comment — "a phone at its dimmest still reads several times this" — is
contradicted twenty lines further down the same file, which records a real
night-time card reading **6**.

`has_screen` has three answers now rather than two. `True` and `False` are the
tracker's and are believed; `None` is a caller that cannot know — `--no-track`,
or nothing following the corners yet — and only then does brightness speak for
itself. Measured on the same dim screen, the gain now climbs 1.5 → 3 → 6 → 8 in
three beats, and the published picture goes from a mean of 20.7 to 114.9.

**And it says when it has run out.** `stuck` was only ever set off the short
end: gain on its floor, no shorter rung, "turn the phone brightness down".
Railed the other way — gain on its ceiling, already on the longest rung, screen
still under target — nothing was reported at all. There is a `too_dim` now, on
the health line and on the live page, saying to turn the phone up or move the
mount out of the shade.

**What is deliberately not done.** The picture is not tone-mapped for the eye.
It would be free and it would look better, and it would also make a rig that
has run out of light *look* fine — which is exactly what the notice above
exists to prevent. The exposure is the truth about the exposure.

**The limit that remains.** With the tracker lost, the gain is still held:
raising it against dark upholstery is what once wound the rig to its ceiling
chasing a card that was not there, and took a minute to climb down from just as
the driver picked the phone up. The exposure is still given back in that state
— measured, 2083us to 16667us, an eightfold recovery — so a rig that shortened
itself into a hole climbs out of it. A phone so dim that the detector cannot
find it even then stays dim until a box is drawn with "▣ Set box" or the
screen is brighter.

### Reading the phone *through* the live view

The live view was written to answer one question — is the camera pointed at the
right thing? — and everything about it follows from that. The whole scene,
shrunk to 480px, the corners drawn on in green, quality 60, and between reads
it is made from the 640x480 luma preview rather than the sensor, because copying
twelve megabytes to make a thumbnail was most of what the picture cost.

There is a second way this rig gets used, and it needs the opposite picture. The
phone sits in the mount pointing at the camera, where it cannot be read or
reached; pair a bluetooth mouse to it and the rig's own display becomes the only
sight of the phone there is. Then the offer card has to be legible in this
picture, and so does whichever button the pointer is over.

The scene view cannot be that picture at any size. Measured against a synthetic
rig frame with the phone in a realistic mount position: the phone lands in
**123x206** of those 480 pixels. Enlarging the `<img>` enlarges those 206 rows.
The information is not in the file.

So `⛶ Phone` publishes a different picture rather than a bigger one — the same
perspective warp the reader uses, from the sensor frame, filling the frame at
1000px tall (800 since Dec 2026, for the Pi's time; the table is the 1000px):

| | scene | phone |
|---|---|---|
| the phone, in the file | 123 x 206 | 573 x 1000 |
| the phone, on an 800x480 panel | 88 x 148 | 269 x 468 |
| file size | 8.7 kB | 23.5 kB |
| compose | 1.8 ms warp + 0.8 ms encode | 1.8 ms warp + 3.2 ms encode |

Three times the linear size on the glass and five times the linear detail behind
it. Not the OCR image, which is contrast-stretched, thresholded and sometimes
inverted — a picture of a page rather than of a screen — and not cropped to the
reading box either, because that box is deliberately the part of the screen a
*price* lives in and the Accept button is outside it on every card shape here.
A view you cannot see the button in is not one you can drive the phone from.

**It is what the page opens on.** Aiming the mount is something you do once, at
the start of a shift or after a bump; reading the phone through the panel is
what the rest of the shift consists of. Landing in the scene view meant the
driver pressed a button to get to the useful picture every time the page
reloaded, and the choice is remembered anyway, so the default was costing a
press to reach the view they had already chosen. `⛶ Scene` is the way back and
it is one press, same as before.

**And the picture is now whole.** `#viewWrap img { max-height: 100% }` was
resolving against a wrapper that took the height of its contents rather than
the height of the row, so the percentage had nothing to measure against and was
ignored. The phone drew 612px tall in a 468px row and `overflow: hidden` took
the difference off both ends — **109px off the top**, which on an offer card is
where the payout is, and 23px off the bottom. It got worse on bigger panels:
137px off the top at 1024x600, 138px at 1280x800. Stretching the wrapper to its
row gives the percentage a number to resolve against, and the phone is centred
in it whole at every panel size the suite measures.

**How big it can get, which is a question with an arithmetic answer.** A phone
is portrait and this panel is landscape, so the picture is bound by *height*:
468 of the 800x480 panel's 480 rows, everything else being the 6px page margins.
Given that height the phone's own shape fixes the width — 269px for the quad
these numbers came from, narrower for a taller phone — and no arrangement of
columns changes it. Splitting the panel 50/50 was tried and measured: the phone
came out the same 269x468, the rest of its 400px column went black, and the
other half paid for it — the address under the figures sliced to 11px of its
17px line, the age line wrapped onto two, and the five controls went from 559px
of bar to 388px, close enough that two of their labels touched. So the
picture's column is sized to the picture and the rest of the panel goes to the
verdict and the controls. The one lever that makes the phone bigger is
`▣ Set box`: a tighter quad is a bigger warp of less phone.

**What it costs.** The sensor frame, which is the copy the scene view exists to
avoid. Composing is actually cheaper than the scene view — that one's expense
was never the shrink but the card inset warped out of the sensor — so the price
is the 12MB copy, and it is the one thing here much dearer on a Pi than on the
machine these numbers came from.

Fifteen frames a second, not the scene view's thirty — thirty now on a cool,
idle Pi, below. This picture is
watched to read a card that is not moving and, increasingly, to see where a
mouse pointer is: the phone is worked with a bluetooth mouse and this is where
the cursor is watched, and a cursor below about ten frames a second stops
feeling attached to the hand. The right number is a property of the machine
rather than of the code, so it is a flag:

```sh
python3 rpi/autopilot.py --screen-fps 20   # raise it until reads slow down
python3 rpi/autopilot.py --screen-fps 6    # or drop it on a busy rig
```

Clamped to 2-30 rather than refused: the failure modes at the ends are a slide
show and a Pi composing frames between camera frames, and neither is worth
stopping a shift over. The sensor delivers 30 a second in the default mode, so
above that it would be paying for duplicates.

**Thirty on a cool Pi, since the cooler** (the owner, Dec 2026: "could the
quality/fps be improved? Especially now with the cooler the pi handles temps
well"). With nothing typed, the phone view now goes out at the sensor's thirty
while three things hold, and at fifteen the moment one does not:

| | thirty | fifteen |
|---|---|---|
| **The Pi** | below 60°C on its own 30 s sample, the `cpuC` the `seen` row carries | at 65°C or over, or no figure at all; between the two, as it was |
| **The firmware** | no throttle word now | any word now (under-voltage, temp limit, throttled, capped); since-boot words do not count |
| **The reader** | idle, and for a second after its last read | a read in flight, or one held for the reader |

Reads come first: fifteen more sensor copies and warps a second on the cores
tesseract is using is exactly the "until reads slow down" above, so the rise
waits out every read and the second after it, when the resample burst and the
verify beat hand over the next. 60/65 is a five-degree band like the heat
guard's, ten degrees under its 70 off, so the extra frames are never what
turns the guard on; the shifts since the cooler run at 28-38°C. The lite
edition never rises. The phone view goes to the rig's screen over loopback, so
thirty costs Pi CPU and no wifi; the scene view, watched on a phone over the
car's wifi, stays at 480px and quality 60.

**Only as fast as the Pi can make a frame** (10 Dec 2026). The owner's rig
said a 1000px frame took 23.3 ms to compose on the Pi (`screenMs`), three to
four times the development machine's figure, with the loop at 19 passes a
second and reads slower by about half. So the rise is held to one frame per
2.5 median compose times (about seventeen a second at 23.3 ms, which the
camera's thirty delivers as fifteen), the phone view is 800px tall rather
than 1000 (a third less to warp and encode), and a read in flight holds it at
fifteen at any temperature.

`--screen-fps` is now a **cap** over that, never a floor: 20 is 20 cool and 15
warm, 10 is 10 always. Two settings in `rpi/config.json`, read at boot (a
restart applies them):

```json
"settings": { "screenFps": 20, "screenQuality": 85 }
```

| setting | | default |
|---|---|---|
| `screenFps` | the same cap as `--screen-fps`, clamped to 2-30; the flag wins when both are given | none: up to thirty cool and idle, as the compose time allows; fifteen otherwise |
| `screenQuality` | the phone view's JPEG quality, clamped to 60-92; the scene view's 60 never moves | 85 |

What was delivered is on the journal's `seen` rows as `screenFps`: frames
published while the phone view was open over the seconds it was open in that
health window, `null` when nobody had it open (or for under two seconds).
Beside `medianMs` and `cpuC`, so a shift says whether thirty cost the reads
anything.

**Only while somebody is looking at it.** The web side already touches
`rpi/.viewing` whenever a browser fetches a frame, and that file now carries
which view was asked for — a query parameter on `/api/frame.jpg` and
`/api/frame.mjpeg`, because an `<img>` cannot set a header. In the file rather
than in an endpoint of its own so the two facts expire together: a mode set by
its own call would outlive the tab that set it, and the scanner would go on
buying sensor frames for nobody. An unknown word, an empty file or an older
server all mean the scene.

It is written through a rename. Once the file had contents worth reading it also
had a window in which it had none, and the scanner reads it on its own clock up
to thirty times a second; catching the truncate makes it see an empty file,
read that — correctly — as "the scene", and cache it against an mtime that may
not move again for a second.

**Where it falls back.** No corners, or corners that have wandered off the
frame, and the scene comes back instead. That is the useful answer rather than
the tidy one: the scene view is the picture that shows *why* there is no phone
view — the phone out of frame, the mount knocked, the outline sitting on a
reflection — and it is the one a driver fixes that from.

`▣ Set box` switches back to the scene on its own. A box dragged on the picture
is sent as a fraction of the camera frame, and the phone view is not the camera
frame; the same drag would land somewhere else entirely and the failure would be
silent — a box accepted, the quad moved, and the scanner reading a patch of car
door. There is nothing lost by switching, since you cannot draw the phone's
outline on a picture already cropped to it.

### Reading the live view

| | |
|---|---|
| **Green outline** | where the corners are *now* — calibration as the tracker has since moved it, not as it was written down. If it is not hugging the phone's screen, see below, or draw it yourself with ▣ Set box. |
| **White inset** | the exact image handed to the reader: de-skewed, cropped to the card, contrast boosted. Literally the reader's own last picture rather than a re-creation of it, so it can lag the outline by a read. If the pay, minutes and miles are legible there, the reader has everything it needs. |

The view refreshes at **the camera's own rate — thirty a second — while the page
is open**, and the phone view at fifteen, or thirty on a cool Pi with the
reader idle. That got cheaper before it got faster:
a snapshot used to copy a 12MB frame, draw the outline on it at full size,
shrink it with an area filter and then warp a second copy of a card the reader
had already made. It now shrinks once with a linear filter, draws on the small
picture and reuses the reader's card — about a quarter of the work, so four
times the frame rate still costs less than the old rate did.

### The rate you ask for is not the rate you get

Composing a frame costs 5.5ms here — 1.10ms to copy, 1.16ms to warp, 3.20ms to
encode — which is a ceiling of 183 a second, and the server delivered 58.7
distinct parts a second when fed by a 60fps writer. Neither of those was the
limit. The limit was the *schedule*.

The snapshot is due-checked once per camera frame and nowhere else, so the only
rates this loop can produce are the camera's divided by whole numbers: 30, 15,
10, 7.5 on the binned sensor. The check was a strict `elapsed > period`, which
always lands on the next one **down** — the frame arriving exactly on the
deadline is a hair early, gets skipped, and its successor is a whole camera
frame late. Simulated against a 30fps sensor:

| asked for | delivered, strict `>` | delivered, nearest frame |
|---|---|---|
| 10 | 7.8 | 10.1 |
| 15 | 10.6 | 15.1 |
| 18 | 15.1 | 15.1 |
| 20 | 15.1 | 16.5 |
| 24 | 15.1 | 30.1 |
| 25 | 15.1 | 30.1 |
| 30 | 16.5 | 30.1 |

So `--screen-fps` was close to meaningless above 15 — 18, 20, 24 and 25 all
delivered the same 15.1 — and the scene view's own default was a third short of
its label. `snapshot_due()` now allows half a camera frame of slack, which takes
whichever frame is *nearest* the deadline rather than the first one past it: an
unachievable rate rounds to the closest achievable one instead of always
downward, and an achievable one is actually achieved.

The slack is measured, not assumed. The loop keeps a smoothed gap between camera
frames, ignoring anything over a second as a stall rather than a rate, so this
stays right on a rig running the 9fps full-sensor mode or the 60fps cropped one.
Before two frames have been seen there is no measurement and the slack is zero,
which costs the first frame of a session and nothing else.

The rows that still do not land on their label — 18 and 20 arriving at 15.1 and
16.5 — are
the honest answer rather than a remaining bug. There is no way to publish 20
frames a second from a sensor delivering 30 without publishing some of them
twice, and a duplicate frame is a wasted encode and a wasted 8.7kB. The number
to reach for on this sensor is 30, 15, 10 or 7.5; anything else is a request to
be rounded.

It does not live on the SD card. The view refreshes up to thirty times a second
while someone is watching, at ~50kB a frame — roughly **5GB an hour written to
the card**, against 5.7MB a *week* for the journal (`journal.WEEK_BYTES`, where
that is measured). Every byte of it is stale two frames later and none of it
needs to survive a reboot, so it goes to `/dev/shm`, which is RAM. `pipeline.py`
has staged its OCR images there all along for exactly this reason; the live
frame simply never got the same treatment, and one hour of somebody watching
wrote more to the one part of the system that wears out than ten years of the
data worth keeping does.

The two sides pick that path independently — this is Python and the web side is
JavaScript — and nothing detects a mismatch, so the server takes whichever
candidate is *freshest* rather than whichever exists. That keeps the view
working whichever the scanner chose, including a rig running an old scanner
against a new server. `FRAME=/some/path.jpg` overrides it, the way `JOURNAL`
does for the offers.

It is also composed from the *preview* stream rather than the sensor. A preview
is a 480px thumbnail of a car interior with a box on it, and making one used to
mean copying twelve megabytes of sensor frame and discarding 99% of it — 8ms of
pure memory traffic, at up to fourteen frames a second. The sensor frame is now
copied only when something is going to *read* it. The reader still gets full
resolution; the only thing lost is colour in a picture nobody reads colour from.

The view is deliberately smaller than what the scanner reads: 480px at quality
60, about 50kB a frame against 136kB at the old 640/80. What limits it is bytes
over the car's wifi, not pixels on the Pi — composing and encoding one costs a
few milliseconds either way. The page also asks for the next frame only once the
last has arrived, so a weak signal makes it slow rather than making it lag
further behind the longer you watch. None of this touches the read: that is
warped from the full sensor frame and never goes near this path.

**A green outline that ends up too small** was possible, and it was worse than
it looked. Three things had to be true at once, and all three were.

**The size test was relative.** It compared a candidate against the corners as
they stood, not against the calibration — so every step was "the same size as
the last one", every step looked reasonable, and the outline walked downhill.
Six candidates each 80% of the one before left it at 63% of the calibrated
screen. Adding the check to the drift path did not fix this: `ease_toward` has
no floor either, it just converges over a few more checks, and a drift-only
collapse emits no `corners re-locked` line at all — so a log's re-lock count is
a lower bound on how far things moved.

**Then the trap closed.** At 63%, the real phone is 1.57× the shrunken box —
outside the band the *other* way. The one thing the tracker exists to find
became the one thing it could no longer accept, with the detector handing it
corners that were exactly right and both gates refusing them. Not "for a
while": a rig sat like that for 1500 checks, twelve and a half minutes, with
the phone plainly in frame, and moved zero pixels.

**And the band was not self-inverse.** `1/0.78` is 1.2821 and the upper bound
was a rounded 1.28, so there was a sliver where A could adopt B and B could
never adopt A back. Measured: a quad at 0.780 of the screen recovers; one at
0.778 never does.

**The size test could not see shape at all.** `span` is the mean of the
diagonals, and a diagonal is one number about a rectangle that needs two. A
1340×230 strip — the Accept button and the dark beneath it — scores 0.82
against a 695×1512 phone and sails through a function called `same_size`. That
is the outline in the photograph, with a readable `$16.05` sitting above it.

So there is one gate now, `looks_like_the_screen`, and it is **absolute** —
measured against the calibration, which never moves, because the phone does not
change size and the mount is fixed — and it checks **shape as well as scale**.
The band is `(0.78, 1/0.78)` so it answers the same question both ways round.

That gate is strong enough to pay for the recovery being quick. A phone put
back used to need twice the agreement of any other move: 4.2s measured, of
which 93% was the counting, and nearer 10s on a Pi because a read in flight
stops the loop honouring the 0.4s recheck at all. It is the same bar as
everything else now:

| | before | after |
|---|---|---|
| phone removed, an Accept-shaped strip in frame | adopted it | refused, corners hold |
| phone put back | 4.2s (≈10s on a Pi), or never | **instant** |
| mount genuinely knocked 150px | 4.2s | **2.4s** |
| a nudge of a few px | instant | instant |
| a hand across the frame for 2.4s | ignored | ignored |

One more thing was hiding this. `status()['drift']` is measured against the
last *save*, and `mark_saved` re-baselines it — so a rig 826px off the phone
reported `corners held, drift 0px from saved` on every health line, forever.
The health line now leads with `wander`, the distance from the calibration this
run started at, which is never re-baselined and can still see the problem after
the file has caught up with it.

**If the green outline covers the whole view, it has not found your phone.** The
screen is located by splitting the frame into light and dark, which needs some
darker surround to split against — fill the frame edge to edge and the brightest
region *is* the picture. That used to calibrate happily on a frame-shaped
"screen", which makes the card region an arbitrary strip of the room and
explains a scan area that looks far too narrow. It is now rejected, and the
overlay says `frame is all screen — back off so a dark border surrounds the
phone`.

Get as close as you like, but leave a margin of something darker down at least
two opposite sides. On a good mount that is the left and right — the phone runs
off the top and bottom, and those edges are the map you wanted rid of.

**When no amount of aiming helps, draw the box.** ▣ Set box on `/live.html`
takes the detector out of it entirely: what you drag is what gets read. See
[Draw the box yourself](#draw-the-box-yourself).

The view drops to a frame every three seconds when nothing is watching, because
a live picture is only worth CPU while someone is looking at it. That rate is
the *preview*; verdicts
are not on a timer at all — a read fires as soon as the picture changes.

**While scanning, the view moves to the app.** The aiming preview only runs
during setup, since the scanner needs the camera for itself afterwards. From
then on `/live.html` shows the same picture: the whole frame with the
calibrated corners drawn on it, and inset, the exact card image handed to the
reader. Aim problems show up in the first, focus and glare in the second. It is
written every couple of seconds even when nothing is happening, so a blank
stretch between offers still proves the camera is alive.

### How fast the live view actually is

The picture on the rig's own screen is what a driver watches to decide whether
to press Accept, so the lag between the phone changing and the panel showing it
is the whole quality of it. Measured end to end through the real page, against a
writer producing 30 frames a second:

| | distinct frames/s | http requests in 5s |
|---|---|---|
| before — polling a still, 60ms floor | **13.7** | 216 |
| polling, 30ms floor | 25.6 | 162 |
| **streaming (`/api/frame.mjpeg`)** | **28.4** | **1** |

Two ceilings had to move. The scanner was composing a view 14 times a second, so
the page could not show more than that however often it asked; it is 25 now.
Composing and encoding one 480px view costs about 2.2ms on a development machine
against synthetic noise — the worst case a JPEG encoder ever sees — so call it
10ms on a Pi 4 with a real frame, a quarter of one of four cores, and only while
somebody is looking.

The other was the page, which fetched a whole still over HTTP, waited, waited a
further 60ms and fetched again — a request, a file read, a response and a decode
for every frame whether or not the picture had changed. The server now holds one
connection open and writes a part only when the frame on disk is genuinely new.

**A viewer on the far end of the car's wifi cannot carry 30 frames a second of
50kB each, and does not have to.** The stream respects back-pressure, so a slow
link receives fewer frames rather than falling further behind the longer it
watches. The rig's own screen is a loopback socket and gets all of them.

Polling is kept as the fallback. A stream is one more thing that can fail — a
proxy that buffers it, a browser that will not render it — and a still that
arrives slowly beats a picture that never appears; the page switches over on its
own after four seconds without a frame.

### 📷 Snap: keeping what the screen looked like, to share it

The panel is a browser on the Pi's own display, driven with a mouse, so there
was no way to keep a picture of it short of a phone held up to the glass. **📷**
on the driving screen keeps one. It sits at the end of the row with the
connection dot, just above the bar of buttons — not on the bar, which holds six
— and one press keeps a folder named for the moment on the rig's clock:

| | |
|---|---|
| `panel.png` | the Pi's display, taken by the desktop's own screenshot tool |
| `camera.jpg` | the live picture the scanner last wrote, with its age |
| `status.json` | what `/api/status` would have answered at the press: the reading on the panel, the reader's text when the reading carries it, the offer on record and the order in the car |
| `reader.jpg` | the card the scanner last read — the greyscale crop as it came off the warp, which `preprocess()` then turned into tesseract's input |
| `reader.json` | the scanner's own account of that read: when, and how long before it answered; the text, the parse and the rate; whether it was a ⌖ read of the whole screen; the offer it has on record and the card's episode; its health counters as they stand; the flags its last heartbeat carried; and the GPS's state and its fix, with the gate's `ok`/`why` on it, or "gps off" |
| `snap.json` | which of those it kept, and for each one it did not, why |
| `map.jpg`, `map.json` | experimental, only when there is one: the newest offer's map band from the last two minutes and its sidecar (see 🗺 Map bands below) — never listed as missing |
| `frame.jpg` | experimental: the scanner's newest full-resolution frame (JPEG 85, scaled down only past 2000 px wide, under 900kB), encoded off the camera loop |
| `reads.json` | experimental: the scanner's last ten reads — time, kind (card box, ⌖ press, auto whole-screen, map label), screen type, crop source, ms, text (to 2kB), dark-skipped, the parse's pay, minutes, miles, pickup and dropoff |
| `build.json` | experimental: the commit the rig runs (short hash and subject), when the server started, its uptime and the machine's — also the first line of the snap's bundle |
| `searches.json` | experimental: per held order, what the NucBox was asked (the end search's key, plan, disc and `also` circles; the last five questions and their candidates, trimmed), its answer and why, the distance band's — and the same for each pickup |
| `mapwalk.json` | experimental: what Map view last drew — each mark and its kind, each place not drawn and why, the caption — as the driving page posted it (`POST /api/mapwalk`, memory only); "not open" when no page sent one |
| `held.json` | experimental: the held orders as `holding.json` stores them, each one's owners and clocks (`of`, `afterOf`, `holdEnds`, `tripTill`, `afterMate`, its pickups' owners), the merged planner, and the finishing watches |
| `journal-tail.jsonl` | experimental: the journal's last 50 rows (held to 200kB) |
| `gps.json`, `health.json` | experimental: the last ten minutes of GPS fixes, and of the Pi's temperature, throttling, heat guard and camera word, one per 5 s; with the `seen` rows of that window and the scanner's counters |

The experimental files are no part: the line the control shows and the
journal row are as before, and `snap.json` lists them under `extras`, each
saved or why not. Each server file is held to 200kB, so a snap grows by well
under 1.5 MB, and one that cannot be written is logged once and left out.
They hold addresses and positions, so they follow the rule below: on the rig,
served only by `/api/snaps`, never synced.

**Why the scanner is asked.** Everything above `reader.jpg` is what the
*panel* knew. A misread is a question about what the *reader* was looking at,
and that never left the scan loop: the crop was made, read and dropped every
read, the health counters reached a log line every two minutes, and the GPS
state was reported nowhere. So a press leaves a request for the scanner in the
handoff directory (`uberscan-snap.json` in `/dev/shm`, naming the folder), and
the scan loop answers into the folder once — with the crop it **kept from its
last read**, never a new one, so the picture is the last one the reader cut
out (a ⌖ read of the whole screen included, and said to be one). The server
waits up to four seconds, polling, and then says
what is missing and why: the scanner is not running, it did not answer in 4s,
or it has not read anything yet. A request older than three seconds is cleared
and logged by the scanner, never answered later, so nothing lands in a folder
whose `snap.json` already says it is not there. Two presses at once are asked
in turn, so one cannot overwrite the other's request.

**When the reader and the panel name different cards**, the control says so
first: **📷 saved — reader and panel on different cards: reader <id>, panel
<id>**. The reader's offer on record is held against the one `/api/status` had
at the press. Both are the scanner's record of the last card that landed, seen
at two moments, so they differ when a card landed between the press and the
answer — `reader.jpg` and `reader.json` are then a read made after the press,
not the one behind `status.json`'s offer — or when the scanner restarted onto
another card. Either way the snap's own pictures and records are of two cards,
and laying `reader.jpg` beside `status.json`'s number would mislead. It cannot
see a card that has not landed yet: a verdict for one leaves both on the card
before. Nothing is said when one side has no card on record — a scanner
restarted after its last card was too old to resume, or a server started under
a scanner that resumed one — because that is not a second card; both ids are
in `snap.json` regardless.

**On the copy at home**, which runs no scanner, the camera picture and the two
reader files are recorded as not applying there, with that reason — not as
missing, not in the control's line and not among the problems on `snaps.html`.

**Each press that keeps anything leaves a row in the journal**, `kind:
"snap"`, naming the folder, the files it kept, the ones missing and why, and
the ones that do not apply — so a snap can be found from the shift it was taken
in after its folder has been pruned. A press that keeps nothing leaves no folder
and no row; it is answered as the failure it was. The row is stamped when it is
written, once the slowest part is in, like every other row the server writes —
the press's own moment is the folder's name — so the journal's stamps still run
forwards past a screenshot that took seconds. Collection only: the offers page,
the CSV and the sync's offer count all pass over it, and nothing reads it into
a rate.

The control answers in place: **📷 saved**, or **📷 saved — no screenshot: grim
is not installed**. It never says "saved" over less than it kept. A camera
picture more than twelve seconds old by its own file time — four of the
three-second rewrites a running scanner makes with nobody watching — is kept
but called old ("camera picture 10 min old"), because a picture of the phone
from before the press is not a picture of the press. That is the picture's own
age, not the panel's rule for a quiet scanner, and the two can disagree; the
screenshot shows what the panel said. A picture written before the rig's clock
was set, or pressed on a clock that is not set yet, is kept with its age
unknown rather than with a number made of two clocks. If the rig does not
answer within twenty seconds the control says so and offers itself again.

**The screenshot needs a tool the Pi does not have by default.** Raspberry Pi OS
Bookworm on a Pi 4 runs a Wayland desktop (wayfire, or labwc on newer images),
which `grim` photographs:

```sh
sudo apt install grim
```

An older image running X11 wants `scrot` (`sudo apt install scrot`), or
ImageMagick's `import` if that is already there. The server runs under systemd
with no desktop session of its own, so it finds the one the desktop account is
logged into — the `wayland-*` socket in `/run/user/<uid>`, or X display `:0` —
which works because the service runs as that account (`User=` in
`install-service.sh`), with the account's `~/.Xauthority` handed to an X tool.
The tool is given eight seconds, well inside the panel's twenty, and killed
after that; a file it leaves has to open and end the way a PNG does, or it is
not kept. Whatever is missing is named in the reply: no tool installed, no
desktop session found, the tool's own error, a picture that is not one or is
cut short, no camera picture yet, the scanner not running, a card too full to
write to. The copy at home, with no desktop and no scanner, keeps `status.json`,
says why there is no screenshot, and records the camera's and the reader's
files as not applying there.

**Getting them off the rig.** **▤ Offers → 📷 Snaps** (`snaps.html`) lists every
snap, newest first, with its pictures — the panel, the camera's and the
reader's crop — and a link to open or save each file, `reader.json` among them
— under the snap's own name, so four `panel.png` in a Downloads folder are
still four snaps. It has its own 📷 press as well, which is the one to use from
a phone: it photographs the rig's display, not the phone's. Underneath it are
`GET /api/snaps` and `GET /api/snaps/<folder>/<file>`, which serve exactly what
the list shows — the folders this server makes and the files a press writes,
real ones, never a link wherever it points; a `snap.json` that is a link is not
read for the list's line, a bundle or a note either, and the folder says it has
none. Each is listed with its age by the rig's clock, or "age unknown" when it
or the clock reading it was never set.
On the rig the folders are in `rpi/snaps/`, beside the
journal (wherever `JOURNAL` puts it), which `.gitignore` covers and
`test_lint.py` holds it to — a picture of a phone with an address on it does not
belong in a commit.

**One file per snap, or per series.** Six files a snap is twenty-four for a
series of four — waiting for offers, the card, after the accept, the Trip
Planner — named alike in a Downloads folder. So each snap on `snaps.html` has
**⤓ one file**, which the rig answers with a single `.html` named for the snap
(`2026-10-08_15-05-03.html`): every picture inside it as a `data:` URI, byte for
byte; each record shown as its text and carried again, byte for byte, behind a
link that saves it as the file it was. It reaches for nothing outside itself —
no address, no script, its few styles written into it — so it opens on a phone
with no signal: `test_dashboard.py` opens one off the disk in a browser at a
phone's size with the network off, and every picture in it draws.
**⤓ with the N newer** takes that snap and every one listed above it — the
series it starts, when the series is shared soon after it is taken, with no gap
between snaps guessed at — and ticking any others puts **⤓ N chosen** on the
bar. Either way they are one
file, oldest first whatever order they were chosen in, a section each under a
list that leads to each, named for the first and the last
(`…_15-05-03_to_…_15-09-41.html`). A name the rig does not have refuses the
whole request and says which, rather than leaving that snap out, and so does a
snap whose press is still under way, whose screenshot can be half written —
the list says "still being kept" for it until it is; a file that cannot be read
by the time the bundle reaches it is said in its place. Built
when asked, never kept, streamed a snap at a time, the next one read only once
the phone has taken the one before, so a slow link holds one snap in the Pi's
memory and not the series: `GET /api/snaps/bundle?snap=<folder>&snap=…`, which
takes only folders the list shows and only the files it lists. Measured on the
development box against the rig's three real snaps of 8 October, fetched over
loopback, median of five: one (the Jimmy John's card, 276kB) is a 378kB file
built in 8ms — base64 and the page around it make a snap 1.36–1.37 times its
size; six (the three, twice) are 2.3MB in 25ms; a full shelf of a hundred (the
three and 97 copies) is 38MB in 375ms. Over ten of those hundreds,
`/api/status`, asked every 50ms, answered within 24ms at worst, and within 3ms
in three of the ten (2.4ms at worst with nothing else asked of it).

**A note on each.** Under each snap is a box for a few words — "trip planner",
"after accept" — kept in that snap's own `snap.json` as `note`, shown beside its
time on the list and in any file it is saved in. It is typed on the phone or the
copy at home, never asked for at the press, so 📷 on the driving screen stays
one click. One line of at most 80 characters, which the box is held to; the rig
refuses anything else and says why, as it does a note on a snap still being
kept or one with no `snap.json` it can read. A blank note takes the note off.
A note typed and not yet saved, and the ticks, survive the list being drawn
again after a 📷 press from the page.

**It keeps the newest hundred, and the oldest go first.** The rig's three real
snaps of 8 October are 276kB, 323kB and 246kB with all six files: panel.png
180–214kB of each (scrot, X11, the 1024x600 panel), the camera picture
18–58kB, reader.jpg 24–45kB and the three records 5–8kB together; a note adds
14 bytes and its own length to `snap.json`. So a hundred is about 28MB — more
than the 16MB `--keep-scans` is allowed, and asked for: a series per offer made
forty ten offers' worth. (An 82kB panel PNG measured earlier came out of
Chromium's encoder at 800x480, not the rig's.) When one goes, the control's own
line names it — **📷 saved — removed the oldest to keep 100: <folder>** — and
so do the reply and the server's log. A press never removes a folder that is still being
filled, its own or another press's, which matters on a Pi that booted before
the network set its clock: those snaps are named for 1970, sort as the oldest,
and the reply says the clock was not set. `SNAPS_KEEP` changes the count.

**Drawn only where the row has room for it.** Its width comes out of the shift
line beside it, whose first figure is the shift's median, so the rule is the
row's own width: below 476px of row in landscape, or 389px in portrait, 📷
would push the median's digits off the glass beside the longest line the
connection shows in ordinary use ("nothing from the scanner for 300s"), and it
is not drawn. That leaves it off the 3.5" hat and a phone held upright, where
it would cut the digits by 19px and 34px; the phone has `snaps.html`. A phone
held on its side has the room and does draw it, and from there, like
`snaps.html`, it photographs the rig's display. The 7" panel keeps 22px to
spare with 📷 drawn.

### 🗺 Map bands: the map above each offer, kept for a study (experimental)

Once per offer — Uber, DoorDash, an Uber add-on — the scanner keeps the map
above the card, straightened and at full resolution, in `rpi/mapbands/` beside
the journal: `<offer id>.jpg` and a `<offer id>.json` saying which offer, which
app and screen, the corners it was cut from, the card's miles, minutes and
pickup, and the GPS fix the journal row got. It is written after the offer line,
on a thread of its own, and nothing on the panel or in any figure uses it: it
is collected for an offline study of where orders drop off, scored later
against the GPS stops. A ring of the newest 400 files and at most 150MB
(`"mapBandsKeep"`, `"mapBandsMB"` in `rpi/config.json`); `"mapBands": false`,
or `MAP_BANDS=0` in the scanner's environment, turns it off.

**A DoorDash band can be the map before it settles.** The band is cut from
the card's first frame read, and on the owner's snap of 2 Nov 16:31 that
frame's DoorDash map was still zoomed in on the car — no route, no pins, no
label — before the app fitted the route and labelled the customer's street.
A study scoring bands should expect some like it. DoorDash's map LABEL is not
read off that one frame any more: the scanner asks it again on later frames
of the same card, two seconds apart, for as long as that offer's card is
read and no label has been (`MAP_LABEL_AGAIN_S`; `MAP_LABEL_LIFE_S`, 75 s from
the first ask, over DoorDash's minute-long countdown), and a label the app
cut with its ellipsis — which tesseract reads as "..." — is the street before
it, as "…" always was. It was five asks at most, and on the owner's snap of
7 Nov all five were spent in the card's first twelve seconds on DoorDash's
**overview heat map** — orange zones, round flame pins, restaurant names in
plain text, no label — while the route and the customer's pill came up only
by the 0:21 frame. An ask whose map holds no label-shaped box (the overview,
or the map still on the car) runs no OCR and is not counted; `MAP_LABEL_TRIES`
(20) caps only the asks that had a box to read and read no street. Measured
on this machine: 33-40 ms an overview ask, 45-48 ms a read of the route's
pill (medians); the Pi's map label read is 140 ms median by
`tools/pi_bench.py`, so an ask every two seconds is under a tenth of one core,
on the label's own thread.

**⌖ over a DoorDash card reads the map's label too.** The press reads the
screen's text, whose one full address on a "Customer dropoff" card is the
store's printed door — never the dropoff — and the customer's white-on-black
pill is not in that text. So the press's own frame is read for the pill, as
a card read's would be, and a street found there becomes the offer's
`dropoffGuess`: approximate, drawn "≈" on the map, never a pin, the GPS drop,
a figure or the press's dropoff answer, which stays "no address". The log
says what the press found — the label, or why there was none ("no label pill
on the map", or the pill it read and refused). The card's store names and
doors are refused as the label however the map spells them ("Rd NW" for
"Road Northwest": the house number and first street word decide), and so is
a label running on past its street into a town: DoorDash's customer label is
a house number and a street, nothing more.

**Where Map view draws the label is held to the card's miles.** A street name
is not unique: on the owner's 20 Nov snap the label read exactly and the
NucBox answered one door of that name 2.5 mi the wrong way, on a job whose
"9.8 mi" were nearly all store to customer. So every answer for the label is
held to R, the job less the road from the card's fix to the store (the
reading the along-route line makes, map-view.js `dashReach`): the one whose
road from the store fits R within the distance band is the "≈"; none fitting,
the label is not drawn, the ring of R round the store is, and the caption says
"≈ label not placed: none ~9.7 mi from store". Router down, no figure to hold
to, or two stores on the card: drawn as before. A town printed on DoorDash's
map is not read for it (another OCR pass on the Pi for a drawing hint).

**The label is looked for on the screen, not on the mount round it.** On the
owner's 21 Nov snap the corners were a coarse box (the frame's whole height,
a margin either side of the phone), so the band held the mount's black too:
0.37-0.40 of it near black, over the 0.35 that marks a dark-mode map, and
every ask stopped there with no box and no OCR — the card's whole life, with
the pill plain on the phone. The band is now cut to its lit rows and columns
first (`MAP_LABEL_LIT`, `map_lit`), which leaves a tight screen box as it was.
**A card for two customers** ("Multiple dropoffs (2 stops)") is asked on
after its first street: DoorDash's map labels one customer at a time, and the
same snap's frames ten seconds apart show both pills in turn. Each street read
rides the offer line (`mapLabels`) and the server keeps the others beside the
guess (`also`); Map view still draws only the first and names the other as
read, not drawn. A pill still where an earlier street was read costs no OCR
(`MAP_LABEL_SAME`). And the band kept here is replaced by the band of the
frame a label was read off, so the study gets the map that named the
customer, not the card's first moment (`MapBands.relabel`, its sidecar's
`label`).

**A band starts at the top of the screen box.** It started 6% down, to keep
the phone's status bar out, and the owner's 2 Nov label sat only 15 rows of
1400 under that edge: a phone sitting a little higher in the mount (2% was
enough on the rendered DoorDash screen) lost it. The map label is now looked
for from the screen box's top (`MAP_LABEL_BAND` in `scan_pi.py`), and the band
kept here is the same, 868 rows of 1400 where it was 784. The status bar is
no label: its glyphs are too thin to be a pill on a light map, and a dark bar
runs the screen's whole width, which the reader never reads; DoorDash's
"Decline" pill reads "Decline", which the parser refuses.

**They stay on the rig.** The map shows street names round a customer's door,
so the folder is in `.gitignore`, the sync never sends it, and the server never
serves it. A 📷 Snap carries the newest band (from the last two minutes) into
its folder as `map.jpg` and `map.json`. To pull them all off by hand:

```sh
# on the Pi
tar czf ~/mapbands.tar.gz -C ~/HTTP_Server/projects/uber_scan/rpi mapbands
# from another machine
scp pi@<rig>:mapbands.tar.gz .
```

## Calibrate

Put a live offer — or any bright screen — on the phone, then:

```sh
python3 rpi/calibrate.py
```

It finds the screen automatically, writes `rpi/config.json`, saves
`rpi/config-preview.png`, and reports the card's height in sensor pixels. It
also **runs one real read against that frame and tells you what it got**:

```
read from this frame: $7.09, 34.0 min, 3.6 mi — the calibration works
```

which is a different claim from "wrote config.json", and the one worth having
before driving off. The preview is that read's own picture rather than a
rebuild of it, so it is literally what tesseract was handed. It should be a
straight-on, sharp, glare-free card.

If the detector locked onto something brighter than the phone, pass corners
by hand:

```sh
python3 rpi/calibrate.py --corners 135,229,830,134,838,1979,70,1874
```

Targets live in the same file — edit `settings` for your `target`, `costPerMile`,
`pad` and `secondsPerItem`.

## Draw the box yourself

The detector is right almost always and useless in the cases where it is not: a
windscreen reflection brighter than the phone, a second lit screen, a phone with
nothing darker around it to be told apart from. None of those can be aimed out
of. The rig reads a strip of the car indefinitely, reports `corners held` while
it does, and the fix used to be ssh and eight pixel coordinates guessed off a
photograph — which is not a fix anyone makes at the roadside.

So say where the phone is instead. On **`/live.html`**, press **▣ Set box** and
draw two boxes, one after the other:

1. **the whole phone screen** — drag round it and press **Next: card box**. It
   stays on the picture as a dashed outline;
2. **where the offer cards appear**, inside it — drag and press **✓ Read both
   boxes**. Or press **No card box** to read all of the screen box, which is
   what a single box always did.

Offers are read in the card box. **A ⌖ press reads the whole screen box** for
the length of its window, because the addresses the driver wants after taking a
job — the trip planner's restaurants and dropoffs — sit outside where the cards
land. One tight box round the cards was the only way to keep the reader off the
map, and it made ⌖ blind to all of that. A read of the whole screen box answers
the press and nothing else: it is the card plus whatever surrounds it, so it is
never merged into the offer, never priced, never written as an offer row, and
never one of the two agreeing reads a verdict waits for.
With no box drawn the same holds for the screen the rig found itself: offers
are read in the crop it places, and ⌖ reads all of the screen.

The card box is stored as fractions of the screen box (`cropBox` in
`config.json`), and the warp is sized to the card box rather than the screen
round it, so a card comes out at the height the reader wants either way. From a
terminal: `calibrate.py --box x,y,w,h --card x,y,w,h`.

The green outline moves onto the boxes within a second or two, which is the
confirmation worth having.

It works during aiming as well as while scanning, and that is the point: when
the detector never finds the phone, the aiming phase is the one that never ends,
so a box drawn there is what gets the rig calibrated and scanning at all.

Three things change together, and they only make sense together:

- the corners become the box you drew;
- **`cropBox` is the card box, or all of the box when none was drawn** — never a
  crop derived inside it. The automatic path derives one
  *inside* the quad, because it knows the quad is a whole phone screen and cards
  differ in height. Nothing knows that about a hand-drawn box, and a derived
  crop would take 15% off the top, which is where the payout is;
- **corner tracking goes off**, and `config.json` records `manualBox: true` so it
  stays off across restarts. A tracker judges candidates against a calibrated
  *screen*; left on, it would refuse everything or, once its stall watchdog
  fired, move the box back onto whatever it believes the screen is. Undoing the
  override is the one thing an override must not do.

**A card taller than the card box.** The card box is drawn once, round
whichever card was up, and a taller card puts its payout above it. On 8 Oct an
Uber "Early look • Order in progress" card's $14.48 sat across the top edge of
a box drawn round a shorter "Exclusive" card: the reader got "gg Pit." for the
payout and the rest of the card whole, and the panel said there was no offer.
Rendered the way that phone drew it (`testcards.early_look_screen`), the box
reads "Pit." at all three mount distances tried.

So a read through a **drawn** card box that comes back with a journey and no
payout — after the second look and the clipping test have had their go — and
with screen above the box to look in, asks `cardfind.find_card` where the card
is: the Accept or Match bar near the box's bottom, the card's sides, then up
to its top. Only a **sure** answer whose top is above the box's is read, through
the same helper as the box, the way up the box's read decided, and clipped the
same way. The reading is kept only if it moves none of the minutes, miles or
deadline the box read, its text holds one dollar figure and no second one (a
found crop is one card; two figures are two cards; a "+$0.50 included" chip or
a "+$2.00 promo"-style line about the card's own pay is not a figure), and its payout is printed
as a card prints one (to the cent, or a whole dollar with its label straight
after). Never on a ⌖ read,
never with the box at the top of the screen box, never on a read that found a
payout.

Measured over 576 rendered screens — the Early-look card, a two-order card, a
card stacked above it with no button of its own, and the short card the box
was drawn on; dark-on-light, light and all-dark; with and without Android's
bar; clean and under glare, a band of glare, blur, banding, a dimmed screen, a
left-hand shadow and a 2° roll; at three mount distances — the Early-look card
was rescued on 73 of 144 and the two-order card on 79 of 144, every one with
the card's own figures; the stacked card on none of 144, and the short card
never through a card found. **No rescued reading carried a wrong figure.**
With the box drawn under the "Est. delivery" line, none of 288.

The one-figure rule came after those, from a screen built to break the
others: a $22.75 card stacked above a DoorDash-shaped $9.40 one (red Accept,
"9.8 mi" on its own line, then "Deliver by 7:15 PM"), one sheet, no button on
the upper card, and the box drawn between the distance and the deadline, so
the box read the deadline alone (`testcards.dash_stacked_screen`). The found
read took the upper card's $22.75 with the lower card's 7:15 deadline, agreed
with the box on the one figure the box had, and was rescued — complete, and
not this offer — on 3 of 60 frames over ten mount widths (the other 57 read
the deadline differently and were refused for it). The lower card's "$9 . 40"
had read as a bare "$9", which is no headline, so the parser did not cut the
text there. A second dollar figure of any kind now refuses the found read:
none of the 60 is rescued (nor are any of 120 more, clean and under glare,
blur, sheen, banding and a dimmed screen — none of which had been before it
either), and the same $9.40 card drawn on its own
(`dash_stacked_screen(upper=None)`) is still rescued, at its own figures, on
all six frames tried. What it cost the cards above:
nothing — the 576 and 288 frames give the same tallies, rescue for rescue,
with the rule and without it.

What it cost a card that prints a second `$` line about its own pay was
measured separately, on the Early-look card with one such line added, dark
and light at four mount widths, 8 frames each. As the rule was first written,
"Early look • +$2.00 promo", "Surge $1.50 extra" or "Boost +$3.00" in the
header, or "$14.48 incl. $3 tip" as the pay line, refused the found read on
**8 of 8** each: no payout, which fails safe — the same as the finder off —
but loses the card. A "+$0.50 included" chip was never counted and was
rescued on 8 of 8. The parser now knows those lines for what they are
(`PAY_PART` in `offer_parser.py`, the same grammar as the chip), so they are
not a second figure: all four, and "+$2.00 Peak Pay", are rescued at the
card's own $14.48 on 8 of 8. A line outside that grammar still counts as a
second card — "Tip $3.00" in the header is refused on 8 of 8.

The same lines **inside** the drawn box, under a headline the box cut off,
were worse, and that was older than the finder: the parser took them as the
payout — "Includes $3.00 tip" $3.00, PASS at $5.1/hr; "+$2.00 promo" and
"+$2.00 Peak Pay" $2.00, PASS at $3.4/hr; 8 of 8 each, with the finder never
asked because the read had a payout. Now they are no payout, the finder is
asked, and the card is rescued at $14.48 on 8 of 8. "Tip $3.00" there is
still taken, $3.00 at $5.1/hr on 8 of 8: it has the word on one side only,
and a grammar wide enough for it would also match "Includes expected tip
$14.48" — a real headline, read with its label first.

It says what it did, and says it of the payout shown rather than of the last
read. The panel shows the merged reading, and a card read once off a card
found and then through the box, at the same payout, is one card with the found
read's figures in it — so once a found card has given a card its payout, every
line of that card with a payout on it carries `cropFrom: "found"`, and the
live view keeps the card found outlined in **amber**; a line with no payout, a
new card or a ⌖ read says `drawn` and takes the outline down, and the next
read of the same card puts both back (`payout_from` in `scan_pi.py`). (Said per read,
as it first was, the second read of the card through the box put "drawn" on
the line and took the outline down while the panel still showed the found
card's payout.) On the panel the payout's label reads **PAY ?** instead of
PAY — the "?" of "ACCEPT ?", look again — because the live view is not always
up and the pay row is the one checked against the phone; `--display`'s panel
puts the same "?" after the payout. A 📷 Snap's
`reader.json` gives both: `cropFrom`, the crop that read's own picture came
off, and `payFrom`, what the panel's line said. The health line and the `seen`
row count rescued reads, per read, as `rescued` beside `clipped`. `"cardFinder": false` in
`config.json`, or `--no-card-find`, turns it off, and the reads are then the
ones this rig gave before it existed, byte for byte — measured against the
reader as it stood before, on 240 rendered reads: the same text, parse, crop,
clipped flag and both of the reader's pictures on all 240. With it on, the 200
of those reads it did not rescue were identical too. The setup line says which
it is.

What it costs is mostly the second read, not the look. Measured on the
development box (x86), 12 frames of each screen — two drawings of it, three
mount distances, two seeds: the finder itself 25–27ms median on the taller cards, against
a 327–334ms read; a sure find is then read again whole, 200ms median more
(178–275) on the Early-look card and 243ms (215–290) on the two-order card. It
is asked only on a read through a drawn box that found a journey and no payout
— and that is not only offer cards. A short navigation sheet ("12 min 3.1 mi"
over an Arrived button) asks it on every read, 15ms median (11–32), and is
found inside the box, so nothing more is read. A tall sheet whose "18 min
6.2 mi" line falls inside the box is sure of a card above it and pays the
second read on every read — 228ms median (203–247) on a 143ms read — before
refusing it for having no payout; the log's sample line says so (`Card finder:
read the card found above the box and refused it: …`), as it says why the
finder was unsure when it was. A trip planner, a tall sheet whose journey is
above the box, and the short card the box was drawn on never ask it. On the Pi
these are **estimates, not measurements**: the same ratios on its 1.4s read
would make a second read 0.8–1.0s more. No guard was added: a reading with no
payout stops the verify beat (`next_verify`), so a navigation sheet is read
again only when its picture changes and settles, not on a beat, and how often
that happens in a shift has not been measured; the health line's median read
time carries whatever it costs.

**A DoorDash stops card taller than the card box.** DoorDash's card with its
stores listed ("$14.10 incl. tips / 3 stops (8.7 mi) · 33 min / <store> /
<its door> / … / Customer dropoff", the owner's snaps of 31 Oct) is a
full-width sheet under a map that fills the top half of the screen, and the
box drawn round an Uber card cut it: "$21.35" flush on the crop's top
(clipped, "pay at the box edge — not trusted") or the read starting at "3
stops (8.7 mi) - 33 min" (journey, no payout). The finder was never sure of
it — its full-width red Accept pill, two reds with the countdown, is "not
solid" on the rendered card and was "not set in a card" on the rig's frames —
and the clipped read, which has no journey, never asked it.

So a read through a drawn card box whose text names DoorDash's stops line
("N stops (X mi)", `OP.STORES_LINE`) and has no payout, with its journey read
(the box's own, or for a clipped read the clipped text's — only its journey,
never the shaved figure), is read again through the box **raised** 0.09 of the
screen, then 0.18 if that found no payout, its bottom where it was
(`pipeline.RAISE_STEPS`, `raise_journey`). The raised read is kept under every
rule a found card is — its own clipping test, no journey figure moved, one
dollar figure, a payout printed as a card prints one — and a stops line in its
own text; never after the finder was sure and its read refused; never with
`cardFinder` off. It is said as `cropFrom: "found"` (PAY ?, the amber outline,
the `rescued` count), with `rescuedBy: "raised"` beside it in the reader's
output (`"finder"` for the finder's). No other card's read changes: an Uber
card or DoorDash's older card has no stops line.

Measured on `testcards.dd_stores_screen` (development box, x86) — one customer
with two orders, two customers ("Multiple dropoffs (2 stops)") and dark mode;
clean and under glare, blur, a left-hand shadow and a band of glare; three
mount distances; the box flush on the payout (`BOX_DD_PAY`) and just under it
(`BOX_DD_BELOW`), 90 frames: the box alone gave a payout on **none**; with the
raise **78 of 90** carry the card's own payout, journey and all (66 by the
raise, 12 by the finder, which is sure of the card under a band of glare), 12
none (a light card in a left-hand shadow whose stops line did not read, so
nothing was raised), **no wrong figure**. A card stacked above it on one sheet
with a bigger payout and no button gives the DoorDash card's own $14.10 at
three widths, never the card above's. **Cost**: one extra read of the raised
crop on each such read, two where the first raise finds nothing — 123ms
median (32–276ms) on top of a 141ms median box read on the 66 rescued frames;
nothing on any other read but a regex over the box's text. On the Pi that is
an **estimate**: the same ratio on its 1.4s read, about 1.2s more per read of
such a card. A card rescued this way has a payout, so the verify beat reads it
again and pays it again on every beat while the card is up.

**What the raise costs on the Pi, measured where it runs.** Each read that
raises the box carries what its raised reads took, kept or refused, from the
first raise to the last answer (`ms.raise` in the reader's output, `None` on
a read that did not raise). The health line counts them in its window and
says the median — `2 raised +1180ms median`, after the rescued count, and
only in a window that had one, so every line from a shift with no stops card
reads as it did — and the same two figures go on the `seen` row and into a
📷 Snap's `reader.json` (its `health` counters) as `raised` and `raisedMs` (0
and `null` in a window with none). The 1.2s above stays an estimate until a
shift with a stops card on it has said otherwise; the first snap after one
has the figure.

**The finder knows DoorDash's stops card now, and the raise is behind it.**
`cardfind.find_card` is handed the warped screen in colour. When its grey
answer is not sure, it looks once more for DoorDash's Accept pill by its red
(`_dd_pill`: rows red across 70% of the screen, one pill-height deep, short
of its sides — both reds, so the countdown is no step) and walks up the sheet
from it with tolerances of its own (`DD_WALK` 6, `DD_CREEP` 2 levels a row,
`DD_SOME` half a block) and a reference per column: the rig's map is only 12
levels off its sheet (215 against 203), and a left-hand shadow ramps 40 levels
across one block. Every test on the answer is the Uber walk's, but one end
block may be left out of the square test. A sure answer says `DD_SHEET`, and
the read of it is held to everything the raised read is: the box's journey
(for a clipped read, the clipped text's — the finder is asked on that read now
too), one dollar figure, a payout printed as one, and a stops line in its own
text. Refused, the raise still runs: a card stacked above on the sheet is in
the sheet's crop, two figures, while the box raised 0.09 reaches DoorDash's
payout first. No Uber card has red, so no Uber screen takes this path; every
Uber picture in `test_cardfind.py` answers in colour what it answers in grey.

Over the same 90 rendered frames: still 78 right, 12 none, **no wrong
figure**, now 77 off the sheet the finder found and 1 off the raised box
(was 12 and 66). The 12 none are the light sheet in a left-hand shadow: the
finder is sure of it now, but the payout is in the deepest of the shadow and
the read of the sheet loses it, as the box's read loses the stops line —
refused for no payout. A card stacked above with a bigger payout reaches the
panel at no width, through neither box. Cost (development box, x86): 171ms
median for the finder and its read on a rescued frame against 166ms for the
raise before — one read of the sheet in place of one of the raised box — on
a 210–224ms box read; the look alone is about 6ms. Dearer on those 12 shadow
frames: about 170ms (the look, then a read refused) where the unsure look
cost 6ms. On the Pi, estimates as above; the `raise` figure on the health line
now counts only the reads the finder could not settle.

**The next read of that card goes straight to the crop that rescued it.** The
rig's 2 Nov health line (build b309e12) said "2 raised +4559ms median": every
read of a stops card through an Uber-shaped box paid for the box's failed read
and then the rescue again, on every verify beat while the card was up. Now the
crop a payout was rescued off (the finder's sheet or the raised box) is
remembered with that read's journey (`pipeline.CARD_BOX_FOR`,
`Scanner.card_box`), and the next read tries it **first**, keeping it only
under the rescue's own rules (`card_box_refused`): its own clipping test, the
same journey to the figure, one dollar figure, printed as a card prints one,
and a stops line where the learned read had one. Kept, the box, the finder and
the raise are skipped (`cardBox: "kept"` in the reader's output, `ms.cardBox`
its time); refused, everything runs as before and the crop is forgotten. No
payout is ever carried — each read reads its own off its own crop. Also
forgotten by a whole-screen read, a box drawn, a corner re-lock, the
accumulator starting another card, the finder turned off, and 15 s after the
read that last kept it. The health line says `N via the card's last box`
after the raised count (and `cardBox` on the `seen` row), only in a window
with one.

Measured over the same 90 frames, each card read four times (development box,
x86): the 2nd–4th reads went from 369ms median to **129ms**, 232 of 270 of
them through the remembered crop, still right 234 / none 36 / **wrong 0**. A
card changed between reads to one on the same journey at $16.40 reads $16.40;
one on another journey refuses the crop and is read by the chain; a card
stacked above gives the DoorDash card's $14.10, never its own. On the Pi an
**estimate**: about 2.4s for such a read where it was about 6.9s, some 4.4s
saved on each read of the card after the first.

**The rescue's next read is started early.** Every link of the chain above
reads a crop that does not depend on the read before it — the finder looks at
the screen, not the box's text, and the raised boxes are fixed steps — only
the choice of which to keep does. So while the box is read, the finder and
its read of the card it finds run on a spare core, and while the box raised
0.09 is read, the box raised 0.18 does (`pipeline._SPARE_WORKERS`); when the
chain reaches a link the answer is there or nearly. The decisions are the
chain's own, in the same order, on the same rules — a link started early is
used only where the chain would have read it, and dropped otherwise.

Two spare threads, one per frame of a paired read (with one, the frame that
got it finished early and the pair still waited on the other: 407ms → 400),
at niceness 10, so they run on what the camera loop and the paired read
leave idle. Measured on the development box (x86, four cores like the Pi),
24 paired first reads of DoorDash stops cards beside a stand-in camera loop
(every 33ms, the gate's thumbnail off a sensor frame and a 640×480 JPEG,
~15ms of work, on its own thread in the same process): **407ms → 259ms**
median per paired read, the loop's tick 15.4/20.7ms median/p95 before and
14.8/19.4 after, no tick a frame late. Unniced the read was the same and the
loop's p95 went to 27.4ms. The Early-look card through the 8 Oct box: 391ms →
270ms. Uber cards that fit their box: 120 → 119 (nothing is read early; the
finder alone runs, and says the card is inside the box).

Accuracy, against the reader as it stood (86eb82a), over 1,076 rendered
frames — the 576 taller-card screens above, the stacked DoorDash-shaped card
at ten widths with and without the card above, the 192 DoorDash stops
frames (the four drawings, eight degradations, three widths, both boxes),
60 under banding up to four times as strong, 72 reads of one card four
times over, and the centred UberX, Shop and DoorDash cards, the planner and
the stops card read whole: **every frame the same figures, crop, text and
rescue**, right 597 / none 417 / wrong 8 both sides (the 8 are single reads
through the drawn box — $4.00 and once $421.00 for an Exclusive card's
$4.21 under banding or all-dark, $5.00 for UberX's $16.05 under glare — no
rescue in any of them, there before and unchanged). Time over those frames,
one read at a time with the spare cores idle: 659 that went past the box,
295ms → 195ms median. On the Pi these are **estimates**: the same ratio on a
first rescued read of ~2.3 s + 3.5–4.6 s puts it near 4.5 s; the health line
now says what it is (`N rescues waited +Xms median`, the reads past the box
and the median of what they waited after the box's read; `rescueWait` and
`rescueWaitMs` in its tally).

Stopped while the heat guard is on (a hot or throttling Pi: work that may
be thrown away is heat for nothing) and under `--no-parallel`; the chain then
reads each link in place, as before. It costs two more engines (MAX_ENGINES
6, ~25MB).

**Not done, measured: skipping the rescue on a rippling frame.** On 3 Nov,
banding 28.5, two raised reads found nothing. Rendered, the stops card under
banding that scores 25–48 between two frames of the light card: the dark
card was rescued on all 24 frames at those strengths, so a threshold
anywhere near 28.5 would have lost 24 payouts the chain reads; the light
card lost its stops line under it, so on 23 of its 24 nothing was raised and
the rescue cost nothing. The time the
3 Nov reads lost is what the raise-ahead saves (one read's wait, not two).

**A card in the pillar's shadow is read again with its light evened out.**
The stops card in a left-hand shadow down to a quarter of its light read no
payout on 12 of the 90 stops-sweep frames: the finder found the sheet, and its
read gave the journey and lost "$14.10", which sits in the deepest of the
shade. When a found card's read gives no payout, the same crop is read once
more with the card's own background divided out first (`pipeline.even_light`:
a 41px closing is the ground, the crop over it the ink); a read that gave a
payout is never read again. The sweep went 78 right / 12 none to **90 / 0**,
none wrong; the 1,076 rendered frames read 17 more payouts (those 12, a stacked
stops card in shadow, three Early-look cards and a two-order card in daylight)
and no figure or journey that read before moved. It costs one read where the
found read lost its payout (~100ms on the development box; those 17 frames
132 → 238ms median; on the Pi an **estimate** of one more read, ~1.4 s) and
nothing anywhere else. Evening out every found read instead read 31 more but
turned two right $21.35s into $21.38 under blur, so it is a second chance and
not a second opinion.

**▣ Set box again is the way to change them.** A box drawn by hand stays until
another is drawn, and nothing on the panel throws it away. There used to be:
⟳ Re-find, pressed with a box in force, looked for the screen on the next frame
and, finding one, made that the calibration and turned tracking back on. On the
owner's mount the screen it finds is the map, not the card, and their report was
that it "tends to get stuck and not let me set it". It was taken off the panel
at their request — AUDITS.md's Settled list has it, so it is not re-added — and
the `/api/recalibrate` route and the scanner's handling of it went with it. A
rig that should find the phone by itself again is re-calibrated without a box:
`python3 rpi/autopilot.py --recalibrate`, or `calibrate.py` with no `--box`.

Same thing from the command line, for a rig you are already ssh'd into — as
fractions of the frame, `x,y,w,h`:

```sh
python3 rpi/calibrate.py --box 0.1,0.35,0.8,0.3
```

Fractions rather than pixels throughout, deliberately. What you drew on is a
480px JPEG of a 2328px sensor frame, and corners measured against one size and
read against another are refused on every check, forever, while the health line
goes on saying the corners are held — see the note under **Calibrate** about a
still of the wrong size.

Six keys in `config.json` are about where to look, and they mean different
things.

- **`quad`** is the calibration — the corners as found when you calibrated.
  Only calibration writes it. The corner tracker judges every candidate's SHAPE
  against it always, and its SIZE against it until an automatic recovery (the
  30-second re-baseline, or the centre rule) moves the size reference onto a
  re-seated phone. That move outlives the run — see `quadAdopted` below — and
  `quad` itself is untouched either way, which is what `wander` on the health
  line is measured against.
- **`trackedQuad`** is where the tracking has got to. Written while scanning so
  the next run resumes without re-converging; ignored by `--no-track`.
- **`quadAdopted`** and **`quadAdoptedFor`** are the size reference a recovery
  moved, and the `quad` it was moved against. Written together by the scan loop
  whenever a recovery adopts a size, so a restart — an update, a crash, a boot —
  judges size against the phone as it is now seated rather than refusing it
  again for the 30 seconds a re-baseline takes. Resumed at start-up only while
  `quadAdoptedFor` still matches `quad` to within half a pixel a corner
  (`track.RESUME_MATCH`), so re-running calibration or ▣ Set box writes a new
  `quad` and leaves them behind without anything having to delete them.
  Deleting both by hand goes back to the calibrated size too. Never trusted for
  shape, which is always judged against `quad`; ignored by `--no-track` and
  while a box drawn by hand is in force.
- **`cropBox`** pins the crop. Normally absent, and then the crop is placed per
  read from the measured geometry. `calibrate.py --full-screen` writes one, and
  you can put a `[x, y, w, h]` box there by hand — the escape hatch if the
  automatic placement ever misbehaves on a mount nobody anticipated.
- **`manualBox`** says a person drew the corners. Written by ▣ Set box and by
  `calibrate.py --box`, and it turns corner tracking off for as long as it is
  there. Calibrating without a box removes it, along with the `cropBox` pin
  that came with it.

Four more are about light, and only the first two are settings a person would
ever edit.

- **`exposureTime`** is the exposure calibration elected, in microseconds — the
  one it measured this phone does not ripple at. `--exposure` overrides it.
- **`analogueGain`** is where the last run left the gain, so a restart begins
  near the light it was last in rather than at a guess.
- **`exposureWhy`** is what every candidate scored, in prose, for a person
  reading the file.
- **`exposureLadder`** is the same measurement for the program: the rungs that
  came back quiet on this screen, and the only ones a bright phone may push the
  exposure down onto. Absent on a config written before this existed, and the
  scanner then says so at startup and keeps its old guess for the one emergency
  it was always used for. Re-run calibration to measure them.

A pin lives under its own key rather than under `roi` deliberately. Every
`config.json` written before the crop became derived carries an `roi`, and
honouring an inherited one would silently disable the placement — including,
for the oldest files, restoring the tight `[0.02, 0.48, 0.96, 0.50]` box that
lost the payout on 13 of 42 test cards. A stale `roi` key is now ignored.

**When the box cuts a card short, the panel says so.** At 15:45 on 8 Oct an
Uber Est. delivery card had its `$14.48` cut in half by the top edge of the card
box — the crop the reader was given, `reader.jpg` in that 📷 Snap, starts
through the middle of the digits. The reader got "Includes expected tip", the
deadline, `8.6 mi` and both addresses, and the line under the verdict said
`scanner running, no offer on screen`. A reading with no verdict now says what
it did read, in words and never a figure:

- `pay at the box edge — not trusted` when the reader found a payout flush
  against the box's top edge and threw the parse away for it
  (`money_is_clipped`, above). That reading is `parse('')`, as empty as one of
  a blank screen, so `scan_pi.emit` now sends `clipped` beside it; without the
  flag it was told `no offer on screen` while the scanner's own log said the
  payout sat against the top edge of the crop. The 8 Oct card missed this path
  only because its cut digits read as `gg Pit.`, which is no payout; an edge a
  little lower would have left them readable, flush, and dropped.
- `pay, no time — box may cut it off` when it has a payout and no time.
- `no pay read — box may cut it off` when it read a time, a deadline, a
  distance or a place and no payout. This one claims no card, because it
  cannot know of one: of the corpus's 18 texts that read something and no
  payout, 12 are not cards at all — the app's zone prompt (5) and Uber's map
  screen (7), which reads as 39 minutes and 1.0 mi. That map is the navigation
  screen a delivery is driven under, so this line will be up for long stretches
  of every delivery; its hedge is what keeps it true there. On the real week's
  5,491 stored frames — the ones kept on offer rows, which the navigation
  screens are not — it would have shown over the zone prompt and nothing else:
  19 frames, five prompts, where `no offer on screen` was true as well.
- `scanner running, no offer on screen` for a reading that got nothing, and
  for one with no payout whose words the reader types as a screen of an order
  taken (`screen` on the reading: `uber.nav`, `uber.planner`,
  `uber.pickupNav`, `dd.deliver`, `dd.pickup`). Before 12 Nov the navigation's
  bar said `no pay read` for the whole of every delivery.

Each is no wider than the sentence it replaced, in the page's own font on the
rig's own panel, the 800x480 one and the 3.5" hat, in either picture, so
whatever `trackNote` appends — ` · tracking 30px`, ` · screen not visible` —
lands as it did beside the old one. The first wordings were 46 and 45
characters: alone they fitted, but beside the drift note they wrapped at
800x480 and on the hat and lifted the verdict label 12px and 5px where the old
line had stayed on one. `rpi/test_layout.py` measures every sentence alone and
with both notes against the old line with the same note, and
`rpi/test_dashboard.py` holds what each one says.

None of them while the camera's word is up (*CAMERA STALLED*, *TOO DARK TO BE
SURE*, under "A rig that was blind for a whole shift"): the line is left empty
there. Each is
about what a reading got, and the reading on hand is from before the word, or
off a frozen picture; "box may cut it off" would send the driver to ▣ Set box
over a camera that cannot see at all.

### The headline is a *net* rate

`costPerMile` defaults to **$0.30** here, and it comes off the top. That makes
the number on screen a rate after vehicle running costs, not the one you get by
dividing pay by time:

| | Live11 | Live12 |
|---|---|---|
| pay, minutes, miles | $7.09, 34, 3.6 | $16.05, 23, 8.4 |
| gross — pay ÷ time | $12.51/hr | $41.87/hr |
| less miles × $0.30 | −$1.08 | −$2.52 |
| **shown** | **$10.61/hr** | **$35.30/hr** |

The arithmetic was always right and always tested. What was missing was any way
to tell: the page showed `$10.6/hr` with a `PAY $7.09` beside it, and the two
do not reconcile without knowing about a deduction nothing mentioned. A driver
checking the number by hand concludes the scanner cannot divide.

So the page now says which it is. With a cost set the headline reads `/hr net`,
the pay figure becomes **net pay** ($6.01, not $7.09), and the caption spells
the deduction out: `$7.09 less 3.6 mi × $0.30 = $1.08`. Set `costPerMile` to
`0` and it reads `/hr`, `pay`, and no caption — the gross number, matching what
you would work out yourself.

Worth knowing: the browser scanner (`ui.js`) defaults this to **0** while the
Pi defaults it to **0.30**, so the two show different numbers for the same
offer. Both now label themselves, but pick one and set it in both if you use
both.

### Both rates, on every screen that shows one

Labelling the headline is not the same as showing the other number, and for a
long time only two of six surfaces showed it at all. The raw rate lived in
live.html's working block and in the offers page; the browser scanner, the
keypad and the rig's own OpenCV panel printed a net figure under a plain `/hr`
and nothing else. So a driver reading $14.7/hr off the dashboard, typing the
same offer into the keypad and getting $21.0, had two screens disagreeing with
nothing on either saying why.

Now every one of them prints the raw figure beside the net one, small, in the
same words — `$21.0 raw` — and **only where the two actually differ**. Where no
mileage came off they are one number, and printing it twice beside itself is
noise next to the one figure that decides an offer.

The dashboard's working block had three separate ways to lose that figure, and
none of them looked like a value the page had failed to work out:

| | |
|---|---|
| a notice was showing | The `:has(#warn)` rule hid the whole block to buy back height. One of the notices is "distance unreadable", a stored property of the merged reading that never clears — so on **52 of one shift's 121 offers** the raw rate was not slow to arrive, it never arrived. Those are the same rows where no mileage came off, so the block had no net line either and rendered nothing at all. It now takes the height from the net line, which is the headline in small type. |
| a short landscape screen | `.working { display: none }` below 380px tall — a phone held sideways to check the rig. It now keeps the raw line and drops the pay-and-time half of it, which is a check against the card rather than a figure. At 480×320 that reads `$21.0/hr raw` on one line. |
| a delivery card | The row divided by the card's *stated* duration, and a delivery card states a deadline instead — so the whole DoorDash half of a shift printed `$8.04 in -- min = $21.0/hr raw`, a sum with nothing under the line. It now falls back to `cardMinutes`, the same fallback the figures below it already used. |

`test_dashboard.py` drives the real page with the real messages at three panel
sizes and asserts the raw row is on the glass, carries a figure, says which
figure it is, and contains no dash. `test_keypad.py` and `test_scanjs.py` hold
the other two surfaces to the same rule in both directions — shown when the
numbers differ, absent when they do not.

### Picking a number

$0.30 is a petrol midsize with some depreciation in it. Built up from parts,
for rideshare miles (tyres wear faster than the brochure says):

| | energy/fuel | tyres | service | depreciation | total |
|---|---|---|---|---|---|
| **Model 3**, home charging | $0.037 | $0.033 | $0.015 | — | **$0.09** |
| **Model 3**, supercharging | $0.090 | $0.033 | $0.015 | — | **$0.14** |
| **Model 3** + depreciation | $0.037 | $0.033 | $0.015 | $0.10 | **$0.19** |
| petrol midsize, 30mpg @ $3.50 | $0.117 | $0.018 | $0.050 | — | **$0.18** |
| petrol midsize + depreciation | $0.117 | $0.018 | $0.050 | $0.10 | **$0.28** |

Energy assumes 250 Wh/mi including charging losses, home at $0.15/kWh and
Supercharger at $0.36/kWh; tyres a $1,000 set over 30,000 miles.

An EV's *running* cost really is about half a petrol car's, and most of what
remains is tyres rather than fuel. **Depreciation is the judgement call**, not
the arithmetic: it is the largest single term, it varies more than everything
else combined, and whether it belongs in a per-offer decision is a question
about your own finances rather than about the car. Leave it out and the number
tells you what a trip costs you today; put it in and it tells you what it costs
over the life of the car.

```json
"settings": { "target": 25, "band": 15, "costPerMile": 0.10, "pad": 0, "secondsPerItem": 0 }
```

`0` gives the gross rate, which is pay divided by time and nothing else.

`costPerMile` can also be set from a screen, without SSH or a restart: the
keypad's **⚙︎ Targets** sheet (**⌨ Type** on the panel) sends it to
`POST /api/settings` when the rig is serving the page, the scan loop takes it on
its next frame, re-reads the card in front of it, and saves it to this file.
Every reading on the panel already ends "after $0.30/mi costs", which is where
the new figure shows. Only that key: `target`, `band`, `pad`,
`secondsPerItem` and `keepPlaces` stay in this file, because the last three
decide how every stored rate is worked out and whether addresses are recorded
at all, and the route refuses a request that names any of them. The copy at
home (`SCANNER=0`) refuses the request rather than writing a file no scanner
reads.

### Picking the target, from your own offers

`target` was the one number here nobody checked. It gets picked once — $25/hr
sounds like a reasonable wage — and every verdict after that is measured
against it.

A target is not a wage. It is a decision about **how long to wait**, and whether
it is right depends on what the next offer is likely to be and how soon it
comes. That is a local fact about a market and a set of hours, not something
that can be reasoned out in advance.

Set it too low and every hour goes on work that barely clears its own costs.
Set it too high and the car sits still: the offers that clear the line really
are better, and there are not enough of them to fill a shift. The first failure
is loud. The second is silent — a screen full of PASS looks like discipline —
and it is the one that keeps being made.

A shift is a chain of cycles: wait for something worth taking, drive it, wait
again. So for a candidate line:

```
earned per hour  =   average net pay of the offers at or above the line
                    -------------------------------------------------
                     average wait for one   +   average trip length
```

Estimating that wait is where the first version of this went wrong, and the way
it went wrong is worth recording. It fitted a renewal-reward model, which needs
an arrival rate, which needs a number of minutes separating "waiting for an
offer" from "not driving". On one real 234-offer recording that constant moved
the answer from 30 offers/hour to 88 as it went from 45 minutes to 5. Everything
downstream inherited it.

The gaps say why. Half are under thirty seconds and ninety per cent under two
and a half minutes; then a cliff, and thirteen gaps of fifteen to forty minutes.
That second group is not the market going quiet — it is the length of a trip,
with no card on the screen to read.

So **Where to draw the line** estimates nothing. It replays the real stream of
offers in the order they arrived: when free, take the first at or above the
line, then be busy exactly as long as that offer said, ignoring what arrives
meanwhile — which is what actually happened to the offers that came in during a
trip. The clock runs until the last trip *finishes*, not until the last offer
appeared; without that, every run got one free trip and a recording broken into
more pieces produced a higher line from the same offers.

### A trip is not a break

That paragraph above about the fifteen-to-forty-minute gaps sat in this file for
a while as a diagnosis nothing acted on. Splitting the recording into runs still
measured each gap from when the previous offer *appeared* — so a driver who
accepted a thirty-minute job and saw nothing for thirty-one minutes was recorded
as having taken a break.

On the 245-offer recording, eight of the fifteen gaps over ten minutes came
immediately after an accepted trip, and subtracting each trip's own length left
between minus nine and plus twelve minutes of real waiting. Raw, those gaps
smear evenly across 15–38 minutes and there is nowhere defensible to cut.
Corrected, the tail is 12, 17, 20, 22, 28, 36 — and then 168 and 953, which are
the actual breaks.

The effect on the answer is the whole difference between having one and not:

| | suggested line, by where the recording is cut |
| --- | --- |
| gaps measured raw | 15min → **$39**, 20 → $35, 30 → $19, 45 → $19, 60 → $19, 90 → $19 — refused as *unsettled*, $21 swing |
| trip time subtracted | 15min → **$19**, 20 → $19, 30 → $19, 45 → $19, 60 → $19, 90 → $19 — **spread zero** |

The same data that could not name a line now names $18–19 and does not care
where you cut it. That is the stability check working as designed: it was
failing not because the recording was short but because the arithmetic was
counting the driver's own trips as time off.

This only knows about trips the driver **tagged**. An untagged take still reads
as a break, and it is not guessed at — so `unexplained()` counts the silences
nothing accounts for, and when the answer is unsettled the page asks for those
rather than for another shift. On this recording eleven trips were tagged out of
233 offers, and tagging a few more of the long silences is worth more than a
whole extra day of scanning.

One honest limit, unfixable from here: while the driver was on a trip the
scanner saw no offers, so periods of real work look like periods with no offers
on the market. That biases the replay *against* low lines, which can't fill a
gap it has no offers for — so the suggested line is, if anything, conservative.

**It refuses far more often than it answers,** and each refusal says which:

| | |
|---|---|
| not enough yet | under 40 offers, two hours, or six trips |
| unsettled | the line moves by more than $6 depending on how the recording is split — it shows the range, and asks for tags on unaccounted silences if there are any, otherwise for more shifts |
| nothing to choose | taking everything earned within 5% of any line, so there is no line to draw |

What it will never report is a dollars-per-hour you would earn. That depends
entirely on how much of the recorded time was driving rather than parked, which
the scanner cannot see: on the same data it ranged from $22 to $78.

### Delivery cards, and where an offer went

Uber states a journey as legs — `19 min (8.5 mi)` — and the reader was built
around that. DoorDash does not state a duration at all. It gives a deadline
(`Deliver by 7:15 PM`), a distance on its own, and the merchant.

Three real DoorDash cards parsed to **nothing**: no minutes, so no legs; no
legs, so no miles; and with no minutes the offer is incomplete, gets no verdict
and never reaches the journal. Every delivery offer that driver was shown was
invisible to the rig.

The deadline is the honest denominator for one of these. It is not the drive
time — it is how long the job occupies you, waiting at the counter included,
which is what an hourly rate is meant to divide by. `parse()` reports it as a
clock time and `rate()` does the subtraction, because a parser that reads the
clock cannot be held to a fixed corpus. A row says which it used:
`fromDeadline` is true when the minutes came from a deadline rather than from a
stated duration.

**Uber prints one too.** An Uber Eats Early look card reached the rig on 8
October reading `Est. delivery 4:15 PM • 8.6 mi` where every Early look card in
the week before it printed `27 min (7.3 mi) total`. It parsed to a payout and a
distance and nothing else, so it was incomplete, got no verdict and never
reached the journal — the same invisibility the DoorDash cards had. The
deadline rule now reads both wordings (one rule, not two: `DELIVER_BY` in both
ports), and the card's merchant and destination are read from the end of that
line, the way they are read from the end of a total leg. Nothing on the panel,
the offers page or the journal row was DoorDash-only: the panel's `min left`,
the offers page's "Time from: the delivery deadline" and the row's
`fromDeadline` say the same of this card as of a DoorDash one.

What this card can still get wrong, and how it shows. The minutes are the
printed time less the Pi's clock, so they are only as good as either: Uber's
time is an estimate, and if Uber moves it while the card sits on screen the
window votes on the readings (`_consensus` in rpi/accumulate.py) and the time
read most often wins — the earlier one, until the newer one has been read as
often. Run through the real accumulator, five reads of `4:15 PM` and then
`4:17 PM` with the clock moving a minute every three reads keep 4:15 for four
more reads, and three of them publish $25.50/hr GO where the card then said
$23.80/hr CLOSE CALL. Nobody has seen Uber move one; it is a limit of the
vote, not a measured fault, and it is left as it is. A frame that loses the
bullet between the time and the distance reads the deadline and names no
place; the window's other frames name them. A
merchant printed without a bracketed branch is stored fused to the
destination, as it is after a total leg — readings of 18 of the week's rows do
that, Taj Mahal Grill's among them. And the distance under the time is the
card's own: a merchant whose name begins with "From" no longer costs the card
its distance, because the charger badge the parser refuses is `from f…` on all
476 of its readings, not any word beginning "from".

| card | reads as |
|---|---|
| `$41.11 … 9.8 mi … Deliver by 7:15 PM … Pickup Papa John's Store 3317` | $41.11, 9.8 mi, 46 min left, *Papa John's Store 3317* |
| `+$16.00 … Additional 6.9 mi … Deliver by 7:08 PM … Pickup Buffalo Wild Wings` | $16.00, 6.9 mi, 39 min left, *Buffalo Wild Wings* |
| `Deliver by 6:39 PM Cherry Cricket 4 items 0.6 mi $8.00` | $8.00, 0.6 mi, 4 items, 10 min left, *Cherry Cricket* |
| `$14.48 … Est. delivery 4:15 PM • 8.6 mi … Dave's Hot Chicken (1985 Vosk Parkway NW, STE 100) … Foothill Trl & Farrowdene Dr, Harrowen` | $14.48, 8.6 mi, 30 min left at 3:45 PM, $23.80/hr CLOSE CALL, both ends |
| `UberX $10.30 19 min (8.5 mi) Ada Fell Rd & Tiggons Dr … 12 mins (6.6 mi) Camp Harlan Pkwy` | $10.30, 31 min, 15.1 mi, both addresses |

A Pi 4 has **no real-time clock**. With no network it boots somewhere in 1970 and
jumps forward when it first reaches an NTP server, which in a car can be minutes
into a shift or not at all — and an hour of skew turns a 45-minute delivery into
a 105-minute one, or into a deadline already passed that wraps to twenty-three
hours, with the verdict looking exactly as confident either way. So the clock has
to earn the right to be used: anything before 2025 is treated as unset, and a
delivery card then goes **unjudged** rather than judged on a guess. Ride cards
state their own minutes and are unaffected.

**Places are stored now**, which reverses something this project used to refuse
on purpose. Without somewhere named, an offer read months ago is a row of
figures that cannot be matched to any job you remember — and a record you
cannot check is not much of a record. The offers page searches on them: type
`papa john` or `wennamocket` into the find box.

Only what the card printed, and only against an anchor the card also printed —
the merchant behind a `Pickup` label, the merchant under a deadline (both ends
under Uber's), the address after a leg. Never free text off the map: the `4 mi
from fast charger` badge and the `(2 orders)` after a store name are both things
a looser reader would have swallowed, and a journal full of half-read map
furniture would be worse than one that cannot be searched by place.

It is a real trade and worth stating plainly. This is a record of where you were
and when, it lives on a card in a vehicle, and it is copied to a machine at home.

```json
"settings": { "keepPlaces": false }
```

turns it off and changes nothing else. The Trip Planner's stops follow it too:
the scanner says on the planner line whether the journal may keep them, and
server.js writes the row only when it may. So does each order's record (the
`order` row below): the scanner says the same on its sighting lines, and with
it off the row keeps times, counts and words — no store, door, dropoff text,
pin or area — and says `places: false`. Two kinds of row server.js writes do
NOT follow it yet, and that is open rather than settled: a destination read off
the phone — the ⌖ `mark` row, and the ends on a `pair` row — is written
whatever this says, because the server does not read the scanner's settings.
And a 📷 Snap is not the journal: it is a press that keeps what the panel was
showing, and keeps it whatever `keepPlaces` says. Its `status.json` holds the
offer line — pickup, dropoff, and where the car was when the card landed with
that fix's quality — and the heartbeat's newest fix; its `reader.json` holds
the card's text and the fix at the press. They stay in `rpi/snaps/` on the Pi,
gitignored, and only the newest hundred (`SNAPS_KEEP`, oldest removed first);
the sync does not copy them home, but **⤓ one file** on `snaps.html` is made to
be sent somewhere, places and all.

### How well the three card shapes actually read

For a long time this was an open question with a confident-sounding answer. The
end-to-end test — the only one that goes picture → warp → crop → tesseract →
dollars — rendered exactly two cards, both light-mode and both Uber-family. The
delivery card's three fixtures were **text**: they went straight into the parser
and never near a lens. So every claim about reading a DoorDash offer rested on a
string somebody had typed out by hand, which is the wrong half to test — that
card is laid out unlike the other two in exactly the ways the pipeline is
sensitive to, with the payout pushed down under a banner, a distance standing
alone with no time beside it, and a shorter card that puts the crop somewhere
else entirely.

It is drawn now, and measured. Reading the payout correctly, at three mount
distances, in both themes:

| | clean | glare | soft | dim cabin | phone turned right up | rippling screen |
| --- | --- | --- | --- | --- | --- | --- |
| ride card | ✓ | ✓ | ✓ | ✓ | ✓ | refuses |
| shop order | ✓ | ✓ | ✓ | ✓ | ✓ | refuses |
| delivery card | ✓ | ✓ | ✓ | ✓ | ✓ | refuses |

**A delivery card is as reliable as a ride card**, and slightly tougher under
ripple — it holds to amplitude 24 where the ride card goes at 18, having fewer
small lines to lose. Glare across the middle of the card, a mount shaken soft,
and a phone dimmed for a night shift all cost nothing on any of the three.

The over-bright column is modelled the way a sensor actually fails rather than
as a multiply: charge that will not fit in a well spills into its neighbours and
the lens veils the frame with a share of its own light. That distinction is the
whole test. A bare multiply leaves black text perfectly black however blown out
the white is, so it would say this condition costs nothing — where in fact the
veiling is exactly what eats the thin strokes of a payout.

Swept from correctly exposed to six times too bright, in steps of a quarter:

```
  ride card       RRRRRRRRR--pp-pp-----
  shop order      RRRRRRRRRR-p---------
                  x1.0 ......... x3.5 ......... x6.0
  R right verdict    p payout misread, no verdict reached    - refused
```

Right up to about **3.25x**, then refusals. In between there is a band where the
payout is genuinely misread — at 4x the reader returns `$16 05`, the decimal
point bloomed away, and the parser makes that $16.00 instead of $16.05. **No
wrong verdict is reached anywhere in the sweep**, and the reason is structural
rather than lucky: the decimal point is a small feature, the journey underneath
it is small text, and both die at the same brightness. A card that has lost its
decimal point has also lost its minutes, so the reading is incomplete and never
gets rated. The first rule holds because the damage is not selective.

Ripple is the one that beats all of them, which is expected: it is the screen's
refresh beating against the shutter, and it is what the flicker-safe exposure
exists to prevent. The amplitudes above are past what a correctly exposed rig
produces.

The number that matters is not in that table. Sweeping ripple from nothing to
well past the failure point, across every shape: **no reading ever reached a
verdict with a wrong payout.** Every single failure came back as no payout at
all. That is the project's first rule holding as a measured property rather than
as an intention, and it is now asserted on every run — each shape, under each
kind of damage, has to be either right or silent, never a third thing.

### ...and the rate is not the payout

That assertion checked `parsed['pay'] == true_pay`, and its own comment called
that "the payout the card was drawn from". But the number on the screen is pay
divided by time, less distance times cost. **Checking one of the three inputs
checks none of the answer**, and the gap was not hypothetical.

Adding the over-bright column above turned one up immediately. A ride card at
three times the brightness it was exposed for read `20 min (7.3 m1) trip` — the
`i` of `mi` bloomed into a `1` — so the second leg handed its twenty minutes to
the sum and none of its distance. The reading was 23 minutes over **1.1 of its
8.4 miles**: `complete`, `whole`, unflagged, and rated at a confident
**$41.01/hr for an offer worth $35.30/hr**.

Every guard missed it, and for the same reason. They all look for a distance
that is too *big* — `check_distance` exists because losing the decimal in
"3.6 mi" turns a 6mph errand into a 63mph one — and this failure produces a
distance that is too *small*, which reads as an ordinary slow trip. Missing
miles are missing cost, so it errs optimistic, which is the one direction that
turns a pass into an accept. The corpus had an instance of it all along, filed
under a name that says the opposite of what it asserted.

So a leg with minutes and no distance now makes the journey's distance
uncertain, and makes the reading **not whole** — which is the right answer twice
over, because another frame is exactly what fixes it: the accumulator merges
legs across frames for this reason, and `whole` is what keeps the loop
resampling until it has. The same rule is in the browser parser, in the
accumulator's merge across a window, and in the shared corpus.

The first version of that rule asked whether some *other* leg had kept its
distance, so one leg losing its miles was caught and **both** losing them was
not — which is the wrong way round, because the second leaves less evidence
rather than more. With no leg carrying a distance the total is simply `null`,
indistinguishable from a card that states no distance: nothing is flagged,
`rate()` charges no mileage for a distance it does not have, and the row is
whole and unsuspicious, so its **gross** rate is pooled into every median on the
offers page beside everyone else's net ones. Measured on
`$16.05 25 min (11.q5 mi) away 17 min (3.q mi) trip`, both distances mangled:
$22.93/hr, whole, unflagged, counted.

It is two legs or more now, and it does not ask about the others. A single leg
was left alone at first, because it can be a total — `$7.09 34 min total` states
no distance and is a whole journey by itself — and one plain leg is already not
whole for having no second half. That exemption has since been replaced by the
question it was standing in for; see *…and that piece of work, done*.

Making `is_whole` read `legDetail` turned up one more thing, which is the point
of the whole mechanism. A merged reading starts life as a copy of the **last
frame's** parse, so every summary field has to be rebuilt from the window or it
describes one frame instead of the sum — `milesUncertain` already was, for
exactly this reason, and `legDetail` was not, because until now nothing read it
off a merge. So a window that had already recovered the trip distance from a
good frame, correct at 8.4 miles and not uncertain, went back to `whole: false`
on the next damaged frame: a card the rig had read correctly stopped being
spoken, kept being resampled, and reached the journal as a fragment. The legs
are rebuilt from the window now, and once a distance is recovered it stays
recovered — which is what merging across frames is *for*.

### What went past unrecorded

The one thing a journal can never contain is what is not in it. Every figure on
the offers page divides by the offers that were *read*, so a rig quietly missing
a third of them looks exactly like a rig missing none — the medians shift, the
suggested line shifts, and nothing anywhere says why.

The nearest honest thing to a miss rate: **a read that found a payout is proof a
card was in front of the camera**, and an accumulator episode that ends with no
journal row is one the rig watched go past. Both are counted, on the same
two-minute beat as the health line, and written to the journal as a
`kind: "seen"` row — the same convention the driver's own tags use, so nothing
that reads offers has to learn about them and the sync carries them already.

The offers page turns the pair into a sentence: *"3 times the scanner picked a
payout off the screen and never managed to record it — 25% of the 12 it saw."*
Usually that is two reads that never agreed before the card was gone.

Two things it is careful about, both of which would make it a lie otherwise:

* **it is a floor, not a rate.** An offer the reader never saw at all is
  invisible to this exactly as it is to everything else. The page says so in the
  same breath rather than in a footnote.
* **it counts sightings, not offers.** One card watched, lost behind a hand and
  picked up again is two sightings of one offer. The wording never invites the
  figure to be compared with the number of rows below it; what it is for is the
  ratio.

Counted on the transition rather than when the card goes, which is the less tidy
of the two and the only correct one: a card still on the screen when the window
closes has not ended, so waiting would drop the last card of every window and
never count one that sat there for a whole shift. The cost is that a single card
can be seen in one window and kept in the next, and that costs nothing, because
both totals are added up over the whole range before anything divides them.

### The drive tally

The GPS logs hold the car's track and never leave the Pi, so the copy at home
could not say how far the car went between jobs or how long it sat. With
`--gps` on the full rig, every five minutes (on the clock's :00, :05, ...) the
scanner writes one `kind: "drive"` row: when the window began and ended, the
miles moved and those moved with an order in the car, and seconds moving,
stopped, stopped with an order, with an order at all, and with no usable fix.
No position, place or address — counts only, about 250 bytes. The miles are
counted from the fixes `gps.py` already judges: while parked, only once the
car is 25 m from where it stood (a parked receiver's own wander), and nothing
across a stretch with no usable fix. A window with no fix at all writes
nothing; lite writes none. `tools/shift_report.py` takes the night's miles,
the share with no order and the minutes stopped waiting from these rows, and
the hours too where there is no GPS log, and prints them by hour block. It is
a description; nothing decides on it.

### When the reading cannot be true

Not every misread is noise. In one shift of 234 offers, three had lost a decimal
point — `$11.84` read as `$1184` — and two had a misread time that put the trip
at 110 and 120 mph. Each was shown in green as **ACCEPT** and spoken aloud:
*"accept, three thousand five hundred an hour."*

A reading outside what a real offer does now gets **no verdict at all**: a colour
that is deliberately none of the other three, the name of the figure to check —
the pay, the time, the distance — and the card's own numbers underneath. The
headline rate is withheld, because at that size it is read before the label
above it.

| | flagged when |
|---|---|
| pay | outside $1 – $300 |
| time | outside 2 – 240 min |
| speed | miles ÷ time over 75 mph, on trips of a mile or more |

Only the direction that produces a wrong ACCEPT is checked. A reading that
*understates* an offer costs a decline, and the next offer is under two minutes
away; one that overstates it puts you in the car for forty minutes for six
dollars. Crawling through traffic at 6 mph is a real thing that happens and gets
a PASS, not a query.

The bounds sit clear of anything genuine in that data — the best real offer was
$45/hr, and the fastest real trip averaged 56 mph over a 115-mile highway run —
so a card has to be misread rather than unusual to trip them. The row is still
written, still complete, and now carries a `doubt` field naming the figure. A
reading this project got wrong is the most useful row in the file.

### A payout the reader saw and could not read

Two agreeing reads are what a verdict waits for, and over rendered frames that
check earned its keep — until the two frames of a read agreed on the same
wrong figure. Of the 1,076 frames `testcards.py` renders (see [A card taller
than the card box](#draw-the-box-yourself)), 9 read a payout wrong, every one
a single read through the drawn box with no rescue in it: the Uber Eats
Exclusive card's **$4.21 as $4.00** (`$4:21`, `$4°21`, `$4. io 1`) or
$421.00 under banding or all-dark, UberX's **$16.05 as $5.00** under glare,
and the Shop & Deliver card's **$7.09 as $7.00** (`$7 .09`) rolled two
degrees. Under banding at 680 and 760 the Exclusive card read wrong on every
one of five sensor seeds tried, and the Shop card on four of five, so both
frames of a read agreed, locked, and through `main()` the card was
journalled, announced and spoken at the wrong figure.

**Cents the card printed and the reader lost are no payout** (`CENTS_LOST`,
in both parsers): a whole-dollar figure followed by a bare decimal point, by a
mark where the point goes with the digits still behind it, or by a space and
then the point. It still competes as the largest figure — a larger one still
wins, and a smaller one never wins in its place — so it can only take a payout
away. `$12. 78` still joins to $12.78. Over the 366 texts with a dollar sign in
the shared corpus no payout moves but one case that already said, in its name,
that such a figure "is refused, not half-read".

**A figure printed without its cents, that no second frame read the same, is
not priced** (`scan_pi.unsure_payout`): the panel shows that read as "no pay
read" rather than a verdict, and the log says which figure it held back. A
whole-dollar card read clean — `$7 Guaranteed`, `$18 * 5.00` — is printed and
priced off one frame as before; one read with something between the figure
and its label (`$19 | Guaranteed`) is priced as soon as two frames agree,
which a paired read whose frames both read it is at once. The journal and the
voice were never reached by the $5.00: both wait for two frames to agree.

Measured over the same 1,076 frames against ea623ed: right 597 / none 417 /
wrong 8 in the sets scored against a known figure became **600 / 420 / 2**,
and the Shop set's one wrong figure is now right. Of the seven figures whose
cents were lost, four now read the card's — the read with no payout gets the
reader's own second look, which reads the headline whole — and three read no
payout; no right figure was lost and no other frame's payout moved. The two
left are the $421.00, which cannot be true and is shown as CHECK THE PAY with
no rate (see above), and the $5.00, which no second frame reads and so is not
priced. Read in pairs over two pairs of sensor seeds through the real Scanner
(rpi/test_money.py), every one of the nine now reads the card's figure, none,
one that cannot be true, or — the glare frame — a figure printed without its
cents, and nothing but the card's figure is priced. Two
agreeing frames reading a whole-dollar figure the same wrong way would still be
priced; nothing rendered does that.

**DoorDash's `incl. tips` is a label.** Its stops card prints `$14.10 incl.
tips`, and the label test knew only "Guaranteed", "Includes" and the rider's
star, so a whole-dollar DoorDash card — `$14 incl. tips` — was a figure printed
with no label. Held off the panel for a read where its frames disagreed, and,
worse, refused outright where it mattered most: a found crop must print its
payout (`pipeline.rescue_refused`), so through a box drawn round an Uber card
all 48 rendered frames of such a stops card (both palettes, both dropoff
tails, both boxes, 600/680/760px, two seeds) read **no payout**. Now `incl.
tips` right after the figure is its label, in both parsers: the same 48 read
$14.00, 33 min, 8.7 mi off the found sheet. Only the word `tip` at once —
Uber's `incl. $3 tip` chip is not it — and the label never lets a figure
through: `$14:10 incl. tips` is still cents lost and no payout. No text in the
shared corpus moves.

## Run

```sh
python3 rpi/scan_pi.py --speak
```

Reads are printed as they happen. `--speak` says the verdict aloud once per
offer, at the point two reads agree — "pass, twelve an hour" — which is the
right output for driving, since it needs no glance at all. `--display` shows a
big colour panel if you have a screen attached, and `--list-modes` prints what
the sensor reports if you want to check the table above against your module. `--save-misses DIR` keeps frames
that failed to parse so you can feed them back through `bench.py`.

`--no-track` pins the corners to exactly what calibration found, instead of
following the phone. Only worth it if tracking is misbehaving — a genuinely
fixed mount loses nothing by leaving it on, and a mount that moves loses offers
without it.

### Gain holds when the phone is away

Gain adapts to a phone dimming itself, measured on the screen's own corner of
the frame. Once the phone is out of the mount that corner is dark upholstery,
which reads as a very dim card — so the gain used to wind up chasing something
that was not there, reaching its 8x ceiling in about 78 seconds. The phone then
came back to a card blown out at 8x and needed a further **minute** of
six-second steps to climb down, which is exactly the minute the driver had
picked the phone up to look at an offer.

Gain is now held whenever the tracker has lost the screen, so what the phone
comes back to is the last value that suited a real card. With `--no-track` there
is no tracker to ask, so darkness speaks for itself: below `LIT_ENOUGH` nothing
in view is a lit screen. A phone that genuinely has dimmed still gets brightened
— it reads several times that threshold even at its dimmest.

### The middle of the frame is the anchor

The card is presented in the middle. That makes "which bright shape does the
centre of the frame fall inside" the one piece of evidence here that never goes
stale — stored position goes wrong the moment the mount is nudged, and stored
size the moment the phone is re-seated, but where the driver aims the card does
not change. The detector already prefers the shape containing the centre; the
tracker now agrees with it.

So a screen holding the centre while the corners are somewhere else is taken as
the phone, after the usual agreement and in about two seconds. Shape still has
to match — that is what tells a screen from the Accept bar beneath it — but
**size deliberately does not**, because a size the calibration refuses is
exactly the state that used to leave the corners stuck with no way out.

It cannot settle every case. Corners sitting *on* the screen at the wrong size
still hold the centre, and that is equally "the phone was re-seated" and "the
outline is on part of the screen"; no amount of looking separates them. That is
what the timeout below is for, and what **▣ Set box** is for when the person
watching can see the rig has it wrong.

### Re-find, when it needed telling (removed)

⟳ Re-find was taken off the panel at the owner's request; ▣ Set box is the way
to fix the boxes. What it did, for the record: **⟳ Re-find** in the live view put
the corners back where calibration left them
and dropped every piece of accumulated evidence, so the next screen argued for
itself from nothing — including undoing an automatic re-baseline. With a box
drawn it did more: it threw the box away for whatever screen it could find.
If the phone really had been re-seated the rig took the corners back about half
a minute later. It was a POST to `/api/recalibrate`, which touched
`.recalibrate` in the handoff directory. The route, the scanner's reading of the
file, the tracker's `start_over`, `cropbox.clear_in_config` and the
`refindRefused` notice are all gone with the button; a `.recalibrate` an older
page leaves behind is inert, and `rpi/test_loop.py` holds that a drawn box
survives one.

### When the corners get stuck

Candidates are judged against the calibration, never against wherever the
corners have drifted to — a relative test has no floor, and six candidates each
80% of the last walked one rig down to 63% of its screen, after which the real
phone was too *big* to be accepted and it sat there permanently.

The anchored test fixes that and creates its own version of it. A screen the
calibration does not recognise can never be adopted, however plainly it is
there: re-seat the phone a quarter further back, or knock the mount closer, and
the size test refuses the real screen on **every check, forever**. The corners
freeze. And because a candidate *was* found each time, `misses` stays at zero,
so the health line goes on reporting the corners held — the green box simply
stops moving and nothing says why.

So there is one bound. Corners that sit off a steady, phone-shaped screen for
`RECOVER_AFTER` (30s) are taken as the stuck party: they move onto it and the
stored calibration is written off as out of date, with a log line saying so.
The health line distinguishes three states now — held, **stuck**, lost — where
it used to call the first two the same thing.

Two things keep that from reopening the walk it replaced:

* **the candidate has to hold still.** A walk downhill is a sequence of
  *different* boxes; the anchor resets the moment one moves away from the last
  by more than the agreement tolerance, so the clock never runs. A phone that
  has genuinely been re-seated sits still, so its clock runs from the first
  check.
* **only the size test is given up, never the shape one.** Size is what
  legitimately changes when a phone is re-seated; shape is what tells a screen
  from the Accept bar beneath it. A strip can sit there all day and will never
  be adopted.

It is a recovery, not a repair: re-run calibration when convenient, or the next
start begins from the same stale corners.

## Keeping the offers

Every offer the scanner is confident about gets one line in `rpi/journal.jsonl`,
so a shift can be looked at afterwards. `journal.html` on the web side reads it
and draws the distribution, the time-of-day blocks and the ride/shop split; the
raw file is JSON Lines and needs nothing but `json.loads` per line.

The write happens on the same confidence the spoken verdict uses — a whole
reading, two frames agreeing, a rate ready — so the file and the voice can never
disagree about what was read. What the two do *not* share is when to forget:
speech resets on any empty read so the next card gets announced, and doing that
here would record the same offer twice every time a glare frame landed in the
middle of a resample burst. The journal forgets an offer only when the
accumulator says the card changed.

A reading can improve after the scanner is first sure of it — a leg arriving
late, an item count two frames behind. That is worth keeping rather than hiding,
so the better reading is appended as another row with the same `id`. Nothing is
ever rewritten in place, which is what makes it safe to append to from a process
that can be killed at any moment.

### One card, one offer

Which readings share an `id` is decided by the **payout**. It is the figure the
card leads with, the one this reader gets right most often, and the one a driver
would use to say "that is the same offer"; the rest of the card moves while the
accumulator collects the legs, which is exactly when the `id` must not change.
Same payout, inside ninety seconds, is the same card.

That rule used to be "an identical reading", which OCR defeats by its nature.
One real Uber card in Wennamocket, seventy seconds, four rows:

| time | pay | minutes | miles | rate |
| --- | --- | --- | --- | --- |
| 19:50:37 | $10.30 | 31 | 15.1 | $11.17/hr |
| 19:51:28 | $1030 | 31 | 15.1 | **$1,984.78/hr** |
| 19:51:41 | $10.30 | 40 | 23.6 | $4.83/hr |
| 19:51:47 | $10.30 | 31 | 15.1 | $11.17/hr |

Four offers, as far as anything downstream could tell — four rows in the export,
four points in the median. There was one card. The middle two are a lost decimal
point and a stale leg merged into a fresh one, and the second of those was
caused by the first: `$1030` declared itself a new offer *and* became the payout
the next reading was compared against, so the correct `$10.30` that followed
looked like a third card.

So a reading the parser already calls impossible cannot claim an identity of its
own and cannot become the one others are matched against. It is still written —
it is evidence, and a gap is worse than a bad row — it just attaches to the card
in front of it.

### Which reading to believe

**Readings of one `id` vote; the majority wins.** This replaced "take the last
row", which is right when a reading improves and wrong when it degrades — the
scanner also re-reads a card every few seconds for as long as it is on screen,
and any one of those can be the bad one. Being last is not evidence of being
right. Above, the majority answer is $10.30/31min/15.1mi whatever order the four
arrive in.

Agreement on the payout counts for more than agreement on minutes or miles. A
row flagged `suspect` never wins however often the same misreading repeats, and
a `whole: false` row loses to any whole one. A tie goes to the later row, which
is the old behaviour and the right one for a reading that genuinely improved.

A whole row is chosen rather than the best of each field stitched together: a
row is internally consistent — its `$/hr` was worked out from its own pay,
minutes and miles — and a composite would have a headline that does not follow
from the figures printed beside it, which is the one thing this project refuses
to show.

A reading the scanner never saw *whole* — a single leg whose "total" the reader
mangled, or a two-leg card no frame caught both halves of — is written with
`whole: false` rather than refused. Such a reading always flatters the offer, so
it must never reach a median, and `journal.html` sets it aside and says how many.
But refusing it made the offer *vanish*, and a gap nothing accounts for is the
worst thing to find in a file being read back months later. If a later frame does
see the card whole, it supersedes the partial row anyway.

Three deliberate omissions:

* **no accept/decline column.** The scanner cannot see the Accept button and
  must never touch it, so anything here would be a guess presented as a record.
* ~~**no OCR text.**~~ **Superseded.** The reason given here was that "the
  useful part is already parsed into numbers; what is left is pickup addresses"
  — and a later change added a `places` column that stores exactly those
  addresses, in the row, in the CSV and in the sync. What was left out to
  protect is now kept beside it, so the omission was costing evidence and
  protecting nothing that was not already there.

  It cost more than it looked. 568 real offers on record and **not one
  recoverable card**: every figure the reader derived is in the file and the
  text it derived them from is not, so every question about the parser has had
  to be answered against rendered replicas. The "Avg. wait time at pickup" line
  that switched the running cost off on a third of one shift was found from
  three mangled fragments that happened to survive in `places` — because the
  addresses were kept and the reading was not.

  The row now carries the reading, truncated at 220 characters: a ride card
  reads to about 80, and the headroom is for the frames where the crop takes in
  a slice of the map, which are exactly the frames worth studying. It adds about
  90 bytes to a 623-byte row, and the 5.7MB a week `journal.WEEK_BYTES` measures
  was measured with it in. It is the last column of the CSV so a spreadsheet puts it
  off the right-hand edge and every column before it keeps the position it has
  always had.

  The protection that mattered is unchanged and is below: `rpi/journal.jsonl` is
  gitignored, and the static server hands over only files whose extension is one
  the site is built from — `.html`,
  `.css`, `.js`, the icons, the fonts, the traineddata. It used to be the other
  way round, a list of paths to refuse, and a list of paths to refuse has to be
  remembered every time something new appears beside `server.js`. It was not:
  `rpi/` and `ssl/` were refused *by name*, so the journal in `rpi/` was safe and
  a copy of that same journal anywhere else was not. `journal-backup.jsonl` in
  the root, `backup/journal.jsonl`, `logs/uberscan.log` — all served in full,
  pickup addresses included, to anyone on the car's wifi. Those are exactly the
  files a person makes when they are being careful with their data.
* **no failing.** A full card or a read-only filesystem costs the journal and
  nothing else. The scanner exists to read offers and keeps reading them.

```sh
python3 rpi/scan_pi.py --no-journal        # keep no record
python3 rpi/scan_pi.py --journal /some/other/path.jsonl
JOURNAL=/some/other/path.jsonl npm start   # ...and tell the web side where it went
```

Flags for the scanner reach it through the server that spawns it:
`SCANNER_ARGS="--keep-scans --screen-fps 6" npm start`, or
`sudo ARGS="--keep-scans" bash rpi/install-service.sh` for the service. That
route did not exist for a long time — every flag below was documented and none
of them could be given to the rig as it actually runs.

The scanner and the web server have to name the same file. Nothing detects a
mismatch: the page simply reports no offers while the scanner writes happily to
somewhere else.


Rows carry the `target`, `band` and `costPerMile` in force when they were
written, because a stored "PASS" is unreadable a month after the target moved.

### The keypad had no test

`ui.js` is the fallback input path: what a driver uses when the camera cannot
read a card, or when there is no rig at all and this is an app on a phone. Its
arithmetic is the shared parser's and is covered by the corpus; the four
hundred lines around that arithmetic were covered by nothing.

Three faults are recorded in its own comments, which is to say all three
shipped, and each is a *confidently wrong number* rather than a crash:

  - **The settings entry is shared with the camera scanner**, which keeps
    `secondsPerItem` and `fullFrame` in it. Writing it back wholesale deleted
    them, so changing anything on this page silently reset the shopping
    allowance to zero — and scan.html then rated Shop & Deliver offers as if
    the shopping took no time. Nothing resyncs the two pages.
  - **`ready` was measured against the padded total** rather than the typed
    minutes. Restoring that bug and typing a payout with a ten-minute pickup
    pad set gives, measured: a green **ACCEPT at $96.3/hr** for an offer with
    no time on it at all.
  - **`perMile` was gross** while the rate beside it was net, so the same offer
    read $1.91/mi here and $1.56/mi on the Pi, with neither screen saying why.

`rpi/test_keypad.py` opens the page in a real browser and presses the keys,
because `ui.js` exports nothing and that is how a thumb reaches it anyway. Forty
four checks: those three, plus what the digits do (one decimal point, two
places, a six-figure cap, a dropped leading zero), stepping between the three
fields, the physical keyboard a rig might have plugged in, the draft that is
kept across a reload and dropped after three minutes — an offer from an hour
ago is a number the driver will read as this one — the logging cap, and the
page still adding up an offer with `localStorage` throwing on every call, which
is private mode, a full quota, or a browser with site data turned off.

Each of the five behaviours worth having is verified by breaking it: restore
any one of them and the check named for it fails.

### A leg is a leg because the card says so

The wait-line fix above matched a phrase. That was the wrong shape of rule, and
probing for others showed why: a promo chip's **"15 min left"** and an ETA
badge's **"arrives in 9 min"** each became a third leg on a two-leg card and
tripped the same guard. A phrase list would have needed both, and then the next
one.

Uber labels every leg of a journey — *away*, *trip*, *total* — and prints its
distance beside its time. So the card's own grammar decides it:

- a minutes-only token **with** a label is a leg whose distance did not read,
  which is the damage the guard was written for;
- one **without** a label was never a leg.

That subsumes the wait line and needs no vocabulary of things that are not legs.
It also **fails safe**: a real leg that loses *both* its label and its distance
is read as not-a-leg, so the other legs' distance is charged instead of none at
all — a cost that is too low rather than absent, which is the less optimistic of
the two errors and the only direction that matters. That is the "charge the
partial distance" idea this work set out to do, arrived at from the other side.

A cap on leg count would have been wrong: a stacked order really does have four,
and the corpus now pins one.

**The field had to survive three hops, and it was dropped at two of them.**
`parse()` builds the legs; `legDetail` projects them; the accumulator rebuilds
them across frames — and `is_whole` re-runs the rule over whichever it is handed.
Neither projection carried `labelled` at first, and neither failed loudly: the
rule simply stopped seeing any leg as labelled, so a card whose distance read as
"7.3 m1" called itself whole again. The suite caught both. `test_accumulate.py`
now asserts the property rather than the instances — every field a leg carries
survives both projections — so the next field added takes the same trip safely.

### The line about waiting that switched the running cost off

The plan was to charge the *partial* distance when a leg lost its miles, on the
grounds that a partial distance is an under-estimate and charging it tightens
the bound. Measuring first showed the premise was wrong, and the real fault is
smaller and worse.

Uber prints **"Avg. wait time at pickup 4 min"** under the pickup address. It is
a duration with no distance beside it, so it matches `LEG`, becomes a **third
leg on a two-leg card**, and trips `legs_short_a_distance` — which reads a leg
without miles as OCR damage and marks the whole distance untrusted. `rate()`
then charges no mileage at all.

The distance was complete the entire time.

The fingerprint in the data is unmissable once you look for it: **67 of the 70
three-leg cards** on one real shift were flagged, and a ride card has exactly two
legs. The uncertain rows are *longer* journeys than the trusted ones — 37 minutes
against 28, 12.8 miles against 7.7 — which is the opposite of what a truncated
distance would look like, and exactly what an extra minutes-only leg produces.
Three of them still carry the phrase in the journal, mangled the way a camera
mangles things: `Avo Wait (ime at pickup`, `walt time at plclaup: min`, `aan at
pickup`.

Replayed over the same 202 offers:

| | before | after |
|---|---|---|
| rated with **no running cost** | 108 (53%) | **41 (20%)** |
| CLOSE CALL | 58 | 27 |
| PASS | 139 | 168 |
| ACCEPT | 2 | **4** |

Twenty-nine offers stop sitting in a capped CLOSE CALL and become honest passes,
because their distance is now charged and they do not clear the target. Two
become real ACCEPTs — green lights the arithmetic supports, rather than ones
manufactured by a deduction that never happened.

Two things it deliberately does not do. **The wait minutes still count**: the
driver still waits, it is time the offer occupies them, and dropping it would
raise the rate, which is the dangerous direction. And **a leg that really did
lose its distance is still doubted** — the guard keeps doing the job it was
written for; the corpus pins both directions, and the mutation that treats every
minutes-only leg as a wait fails on the second.

The pattern is forgiving because it is read through a lens, and it is consulted
only in a short window around a leg that already matched, so a stray "wait"
elsewhere on the card cannot invent one. It looks **before** the figure as well
as after, because the card prints the phrase first.

### Keeping enough to answer the next question

Every parser fix on this page was found from evidence that happened to survive.
The wait-line was found from three mangled fragments that lived on in `places`
because the addresses were kept and the text was not. The distance thrown away
by a length check was found because the text finally *was* kept. Each time, the
question could only be asked because something had been recorded for a different
reason.

Three things were still being discarded, and each is the answer to a question
that has already come up.

**The line breaks.** `parse()` works on `normalize()`'s output — whitespace
flattened to single spaces — so no rule has to care how the engine broke the
lines. That flattening throws away *which line each figure sat on*, and a card's
meaning is partly in its lines: `2.4 mi · 20 min` on one line is one journey,
while a distance and a duration on separate lines are two different facts. Both
of the last two parser fixes were rediscovering line structure from punctuation
because the structure itself had been dropped before anything could look at it.
The journal keeps the unflattened reading now; `normalize()` is deterministic,
so the flat form can always be made again from it.

**Every frame, not the one that won.** A card is read four to eight times and the
frames disagree — that disagreement is the entire reason the accumulator exists.
Only the winner reached disk, with no account of what it beat, so the one record
of what this camera does to a real screen at night was the single reading that
happened to come out on top. Distinct readings are kept, deduplicated (a card
sitting still says the same thing repeatedly) and capped at eight, and they go
into the CSV as a `scans` column joined with pipes.

**The picture itself** — `--keep-scans` (`SCANNER_ARGS="--keep-scans" npm start`
on the rig as it runs). This is the one that changes what can be asked. Whether
a crop was too tight, whether a threshold ate a decimal point, whether a
different psm would have found the missing leg: all of it is
answerable offline from the card image and *none* of it is answerable from the
text, because the text is what the damage left behind. What is written is the
greyscale card as it came off the warp, **before** `preprocess()` — a picture of
preprocess's own output cannot be used to judge preprocess.

**Except the reads the rig was unsure of, which are kept always**, in
`scans/doubt/` beside the journal: one picture per offer whose row says
`milesCorrected`, `milesUncertain`, `suspect` or `doubt` — the read that first
landed it doubtful. On the owner's week that was 338 of 1,166 offers, 328 of them
on the decimal-point guess, and whether each guess was right is a question only
the picture can answer. Same cap, 400 pictures (about 16MB, about eight days at
that week's rate), oldest first, and the log says once when the folder reaches
it.

**And the cards that showed a payout and did not parse into a journey**, in
`scans/unparsed/` beside it: the first such read of each card, the greyscale
picture and, beside it under the same name, a `.txt` of the text the reader
made of it. This is where a layout the parser has never seen lands — a new Uber
card, and the first DoorDash cards this rig reads, which will arrive exactly
like this: the payout is the one thing every card prints the same way, and the
rest is in a grammar the parser does not have yet. The log's sample line quotes
one such text every twenty seconds at most and nothing else was kept; a layout
is built from pictures of it. Which reads count is one rule, `read_why` in
`scan_pi.py`, shared with that log line (its "a payout but no journey"). Same
cap as the doubt folder, 400 pictures, and the cap takes each `.txt` with its
picture. Never off a ⌖ read — that is the whole screen box, a map or a planner
round the card — and nothing with `--no-journal`. Not only new layouts land
there: a card whose first read found the payout and not the journey, and whose
next read parsed, keeps that first read too — 59 of the 1,166 cards on the
owner's measured week. It is written before the next read exists, and at its
first read such a card looks the same as one that never parses.

Everything else is off by default, because this writes to an SD card in a car
and a feature that quietly fills one is worse than a feature nobody has. Bounded even when on: 400
pictures, oldest first, about 40kB each. Written only on the reads that land a
row, so what is on disk is the offers in the journal rather than every glance at
an empty mount. Named by offer id and stamped, so a row and a picture can be put
back together months later with no second index to go wrong — and sorting the
names sorts them by time, which is what lets the pruning be a slice. Never fatal:
this is evidence, not the job.

They land in `rpi/scans/`, which is gitignored for the same reason the journal
is, and more so — a photograph of the driver's phone with the addresses on it is
the same fact in a stronger form.

**And the export had no test at all.** It is the one path by which a shift's
readings leave the rig, and every question on this page was answered from the
file it produces, so a column silently missing from it costs a whole shift of
evidence and shows up as nothing. It is checked now.

### Both ends of the job, lost to a length check

Stacking two orders needs to know where they go, and the first measurement of
that said only **26%** of cards yielded both ends. That number was not about the
cards. It was about a `> 60` in `find_places`.

The commonest delivery card states one total leg and then both ends of the job:

```
27 min (7.3 mi) total   Rick's Hotwings (Tellmoor)   Holby Place Dr NW &
Marlestock Pl NW, Ivyhame
```

There is no `Pickup` label to anchor on and only one leg, so the leg-tail rule
took the whole thing as ONE place — 71 characters of merchant and address
together — and the 60-character cap threw it away entire. Not truncated:
**discarded**, both ends, silently, on 53 of one shift's 210 cards.

The card's own grammar separates them. Uber prints the merchant with its branch
in brackets, so the closing bracket is the seam. Two more rules came out of the
same measurement:

- **An address ends at its town.** Nothing on the card marks the end of one,
  which is what left `Lakeview Ter & Windmill Dr, Dorvan ill` in the journal —
  the `ill` is the bottom icon row. A comma, a capitalised name or two, and
  stop. The possessive is allowed, because a card does not always end on a town:
  `Ruswold Road, Johnny's Hideaway` ends on the venue, and a first version cut
  it to `Ruswold Road, Johnny`. "A name or two" took its second name off the
  NEXT line, though, because the reader's lines are joined with a space: the
  rig's Jimmy John's snap of 8 October read the Accept button under the card
  as `Pverel 8) 4 P` and the dropoff went to the journal as `Gloamwood Pkwy SE,
  Solvane Pverel`. A town now takes a second name that begins the next line
  only when that line is address-shaped — `Garlow` / `County` and `Gorrel` /
  `Springs` wrap and are kept — which refuses it on 97 of the week's 6,657
  frames and texts, 53 rows, all of them furniture or the next field. And
  `Matching may take longer`, the chip under an Early look card's destination,
  ends a place the way `Avg. wait time` does: on row 6 it had gone into the
  journal as the dropoff `Hwy NW &N @ Matching may take longer`, and on six rows
  it made the destination too long to keep — on three of them on every frame,
  so the row went to the journal with nowhere to go. That card's other
  furniture, `Includes expected tip` and the `Early look` badge, ends one too.
- **Scraps between the comma and the town are not part of the address.** The
  map behind the card ends one line and begins the next with icon-row scraps,
  so `…, 28 kt Tellmoor` never matched the town rule and was kept whole, and
  two readings of one address with different scraps were two places: the
  offers page drew them as a two-stop route. Where the town does not follow
  the comma of something address-shaped, the scraps after it come out first.
  On the week, published rows showing one address twice go from 15 to 9, and
  published ends with a scrap before the town from 71 to 12.
- **The card's route line is not a divider.** An Uber Eats card draws a line
  from the pickup's dot to the destination's, and the reader returns it as a
  pipe at the head of the lines it crosses. In front of the merchant's
  bracketed branch (`| (Dorvan)`) it had cut the merchant's name off — the
  branch was read fused to the destination as the PICKUP, on the panel's
  first reads of rows 643, 891 and 904 and in row 86's journal row — and in
  front of an address's wrapped last line
  (`| NE, Ashenhaven`) it had made that line a place, published as the dropoff
  on rows 61, 277 and 309. It is a divider only where it starts a place. Row
  309 still publishes `SW, Harrowen`: the reader put scraps between its pipe
  and the town, and this does not read through them. Row 61 now publishes no
  place: joined, its merchant and address are over the 60-character cap with
  no seam to split them, where before it published the merchant fused to half
  a street as the pickup and `Ln, Gorrel Springs` as the dropoff.
- **The leg-tail window is 130 characters, not 80.** With merchant and address
  sharing one tail, 80 cut the town off the end of the half that matters:
  `Triple Branches Ln & Tamarack Ct. Dor`.

And one that was never about this card at all. **The two parser ports had
drifted**: the JavaScript split a tail on a pipe and kept both halves, and the
Python cut at the pipe and dropped everything past it. A pipe is what a camera
makes of a divider, so no hand-written fixture had one and the shared corpus
never saw the disagreement — while on 21 of one shift's 309 cards the phone
stored a dropoff the rig did not.

| of 210 untruncated cards | before | after |
|---|---|---|
| no address at all | 64 | **14** |
| one end only | 68 | 54 |
| **both ends** | 78 | **142** |

The two ports now agree on all 309 real cards across pay, time, distance and
addresses — a stronger check than the fixtures alone can make.

**A stray that the corpus caught.** Somewhere in this work `'L': '1'` got into
`DIGIT_FIX` in both ports. It looks harmless and it is not: `53L min` becomes
531 minutes, and the corpus has a case for exactly that shape — "a leg whose
minutes have rubbish stuck to them is not a leg" — because two stacked guesses
is how noise becomes data. It failed four checks in both languages.

### Two orders at once, and the question this rig can honestly answer

Working two apps, the driver accepts an order and a second offer arrives while
the first is still in the car. The question is whether both fit.

The obvious answer is to map the four addresses and route them. **This rig
cannot do that, and the driver's own 836-offer export is what says so:**

| | |
|---|---|
| the car's network | offline most of the time — nothing can be geocoded while the card is on screen |
| caching geocodes ahead of time | 971 place sightings, **814 distinct**. A cache built from three days of driving covers **11%** of the next day's. Restaurants repeat; customers do not. |
| the town, where it is stated | on 69% of addresses — but 66 of 177 say "Solvane", which is twenty miles across. A centroid there is not a location. |
| a deadline to be "in time" against | **not one card in 836 stated one** |

So the rig does not pretend to know the geography. It answers the part that is
arithmetic — the part a driver cannot do at a glance, and the part the card
really does state — and it answers it as a **range**:

```
+ the one you have: $20–34/hr over 30–50 min · beats finishing alone
```

**worst** is the two jobs sharing no road at all: the new one starts when the
old one ends and the minutes add. Any overlap at all makes it better, so it is a
true floor. **best** is the new one riding along inside the old, costing only
the longer of the two. Nothing can beat it. Where between them the truth sits is
a fact about two maps on a phone the driver is already holding.

That is the division of labour: the rig does the arithmetic the driver cannot do
while driving, and the driver does the geography the rig cannot see. Naming a
single number would be claiming that geography, which is the one thing it must
not do.

**What the rows now keep so that this can be reopened.** Every card states its
journey as a total, and part of that total is driving to the pickup rather than
doing the job. The parser has always read the split — Uber labels the leg
`away` — and the journal threw it away, keeping only the sum.

That sum is the right figure to judge an offer on, because the driver spends the
approach either way. It is the wrong figure for any question about *where* the
work is, because the approach moves with wherever the car happened to be when
the card arrived: the same two places produce a different total every time. So
no row could ever say how far apart two places are.

`toPickupMinutes` and `toPickupMiles` are on every row the RIG writes from now
on, and null wherever the card did not split it, which is most delivery cards.
Null and not zero: a zero would be subtracted, the approach would vanish into
the job, and the result would be a confident wrong distance rather than an
absent one. See `to_pickup()`, which refuses three separate ways.

Rows the browser writes — a typed offer, or a card the phone's own scanner read
— do not carry the pair at all: `journal-client.js` builds its own row and has
never had these fields. They are a minority of the journal and they are not
wrong, merely silent, which reads the same way as a card that stated no split.
The measurement counts a row without them as one whose approach is unknown.

It is recorded ahead of anything being built on it because the journal is
append-only. A row already on disk cannot be repaired, so every shift that went
by without this is a shift nothing can go back for.
`tools/measure_places.js` reports what share of the history is clean, and that
share rises on its own.

### What 103 real offers said about mapping any of this

The driver exported a shift and asked whether there was enough location in it to
draw a map. Measured on that file rather than argued about:

| | |
|---|---|
| offers | 103 |
| cards printing `Customer dropoff` and no address | 48 |
| legs on the card | one on 91 of them |
| `toPickupMinutes` / `toPickupMiles` filled in | **0** (see below — the parser could not read the layout yet) |
| dropoffs the parser recorded | 57 |
| ...that were the pickup again | **35** |

Three things follow, and the first two are corrections rather than opinions.

**The approach split does not exist on these cards — half right, and the
wrong half is the half that stopped anyone looking.** 91 of the 103 state one
leg — `2.9 mi • 21min`, or `43 min (8.9 mi) total` — and never separate the
drive to the restaurant from the drive to the customer. That much holds. What
followed from it did not: "anything built on subtracting the approach would be
building on almost no data" was read as settled for months, and it was measured
on 103 cards.

On the owner's full week of 1,166 the field was null on **every single row**,
and the reason was not that the cards do not state the split. It is that the
parser could only read it as the WORD `away`, which appears on **0 of 1,166**.
110 of them print the split plainly, as a layout:

    $26.04
    8 min (3.2 mi)                                 <- the drive TO the pickup
    Ostor Chase NW & Ostor Overlook NW, Tellmoor   <- the pickup
    39 mins (25.1 mi)                              <- the trip
    Hale St NE & Ilsen Village Pkwy NE, Solvane    <- the dropoff

`laid_out_approach` reads that order and sets the same flag `away` would have
set, so `to_pickup` stays the only rule that decides. It fires on **103 of the
1,166** once the accumulator has folded the frames — 8.8%, where the approach
is a median 35% of the card's stated miles. Not by size: on the two-leg cards
the first leg is the shorter one only 62% of the time, so taking the smaller
would be a guess dressed as a reading and every fourth one would be wrong.

**The parser was inventing destinations.** Of 57 dropoffs recorded, 35 were the
restaurant the driver was collecting from, recorded as where the customer lives
— the commonest wrong answer the parser gave, and on its own enough to make a
map of these rows meaningless. `find_dropoff` refuses two ways now: when the
card says `Customer dropoff` in its own words, and when the answer would be the
place the job starts from. That took the 57 down to 22, and cost exactly one
genuine pair.

**What is left is real but thin.** 22 of 103 offers name two distinct ends, and
they are proper street addresses — `Payne Rd & Stately Dr, Marrowick`,
`Villa Mora Hwy, Dorvan`, `Hazelmire Dr, Vantell`. That is the honest ceiling
for mapping the offers themselves: about one in five. The other route to a
destination is the ⌖ Dropoff scan, which reads the address off the phone and is
the only place a customer's full address ever appears.

**That scan now runs before the decision as well as after it.** It was built
for the screen that comes after the accept, and that is the wrong moment: the
driver's own words are *"for doordash orders I need to tap the customer drop
off location to show the address when screening so it would be possible to
search on the map"*. They reveal the address BEFORE deciding, because where a
job ends is half of whether it is worth taking — and the rig was looking away.

So ⌖ Dropoff appears in one more state: no order in the car, a card on the
panel, and no destination on it. It asks to be pressed only when the card
REFUSED one — `endRefused`, which parse() and the accumulator both now report,
because "Uber printed *Customer dropoff*" and "the reader found nothing" arrive
identically as a null dropoff and only the first is a state a tap can fix — and
only on a card the panel is not telling the driver to PASS. On the real week
457 cards refused a destination with none read, 400 of them rated `no`, and not
one of the 400 was ticked as taken; the 4 that were ticked were go or warn. So
the offer line carries the card's own `state` and the ask drops to 57 a week.
The button still shows on a PASS card and still reads the address when pressed;
it just does not ask.

The address then lands on the card being screened rather than on an order in
the car, appended as a note naming the offer the same way a tick is. server.js
used to refuse exactly this, and the paragraph saying so was right about the
danger and wrong about the guard: *"Read with nothing held, this is an address
belonging to no job"*. The guard that was doing the work was never "an order is
held", it was "this belongs to something identifiable" — so it became
`screeningCard()`, an id and a two-minute clock. An address read long after the
card left the screen still lands nowhere.

**With an order already in the car** the same press went onto that order
whatever the phone showed, and replaced the end it had — measured against the
real server at b337a44, with carrying two off and on. It is now the card's only
when the press reads the card's own place popup, the order's only when it reads
that order's navigation or Trip Planner since its ✓ Took, and otherwise the
chooser asks — ①, this card, or Neither — and files nothing unless one is
picked (`Assemble.pressBetween`). A card given its end that way says so in a
chip, `END · from ⌖`.

`map.html` is where to look at all of this: it pins what it can, joins the two
ends of each job, and — the half that matters for checking — lists what it could
not place and why. Four things were wrong with the first draft of it, and they
are in [the section on the map](#four-faults-in-a-page-built-to-find-faults).

**ACCEPT only when the whole range clears the line**, for the same reason a rate
with no running cost taken off it cannot earn one: a range that straddles the
target is a maybe, and a maybe drawn in green is a wrong answer.

The order in hand is pro-rated by its remaining time rather than counted whole.
A driver twenty minutes into a twenty-five minute job is not earning the entire
fare in the last five minutes, and treating them as if they were makes "just
finish it" beat everything on earth in the closing moments of every order.

**It expires on its own clock.** A driver pulling into traffic will not reliably
press a second button when they drop off, and an order that never ends puts a
stale job's minutes against every offer for the rest of the shift — a wrong
number that gets more wrong the longer it sits. The card's stated duration ends
it, at half again that plus ten minutes, because orders run long. Ending it
early costs a figure the driver could have used; ending it late costs a wrong
one, and only the standalone verdict is unaffected either way.

The order in hand survives the ignition. It is written synchronously to
`holding.json` beside the journal — not into it — on every accept, read back
once at startup, and removed by `Drop`. A restored order is asked about through
the same `holding()` as a live one, so one that has outlived its stated time,
half again, and ten minutes is refused whichever side it came from, and so is
one stamped later than the clock reading it (a Pi boots in 1970).

`Drop` puts it down sooner, and leaves the mark alone: the mark is a permanent
fact — this offer was taken — and dropping it off does not make that untrue.
What the press does add is a second fact, a `kind: "drop"` row naming the offer,
when its card was on the screen (`acceptedAt`) and when Drop was pressed (`at`,
and `seq`, so two drops of one offer are two rows to the sync rather than one).
It is **collected and read by nothing**: it exists to be held against the card's
stated minutes once a week of it exists, and an elapsed time turned into a rate
on the panel would be the re-timing that is refused on measurement. A press with
no order held writes nothing, so a delivery that ran past the hold's own expiry
leaves no press row; the expiry writes one instead, `by: "expiry"`, dated when
the hold's clock ran out (once per order, and once for an order a restart finds
already expired). That is when the rig stopped counting the job, not when it
ended, and `tools/shift_report.py` says "expired" and times nothing off it. And the row names the order the rig was *holding*, which with two
jobs in the car is the last one ticked: a Drop at the first delivery puts down
the second. On the week of 1,166 offers, 7 of the 31 ticks landed inside an
earlier tick's stated minutes, and in 6 of those the earlier job was stated to
end first, so a drop row is one job's elapsed time only where no other tick
overlaps it.

**A Drop can be taken back for ten seconds** (the owner, 22 Oct 2026). After
the panel's Drop — or the offers page's In car Drop, the same press — puts an
order down, that same button reads **↶ Undo** for `UNDO_DROP_MS` (10 s), and a
press puts back exactly what the Drop took: the list as it stood, each order
with its fields, pins, planner, batch and add-on links and its clock, and the
addresses that were waiting between them, from a snapshot server.js took at
the press (`POST /api/drop-undo`). It first writes a `kind: "undo"` row —
`undoes: "drop"`, the offer's `id`, the drop row's own time as `dropAt`, the
`holdId`, ids and times only — and `tools/shift_report.py` reads the drop row
it names as never pressed. Refused, with nothing changed, after its ten
seconds, or once the car has changed some other way (a Took, the GPS drop,
another Drop, an expiry). The GPS drop, an expiry and a Took that replaced an
order are not undone here. The snapshot is process memory: a restart forgets
it.

**Each order leaves one record behind** (the owner, 7 Nov 2026: "document as
much as possible about an order ... It is helpful for records later"). When an
order leaves the car, by any road — Drop, the chooser, the GPS drop, the
completion screen, the offers page's untick, a Took that replaced it, its own
clock, the panel's Took taken back, a boot that could not restore it — server.js
writes one `kind: "order"` row (`orderRow`), in the same append as that end's
drop row: `id` the holdId, `offer` the card's id, `how` and `rule` (how it
ended, in a word and in words), `card` (pay, card and billed minutes, miles,
deadline, stops, the verdict and $/hr the panel showed, how many times it was
read, the pickup and dropoff as printed), `times` (offered, took, at the door,
pressed, ended, the restarts it lived through), `pickups` (each store, its
door, its pin and who pinned it or why not, whether and how the car was there,
from when to when, the odometer then), `dropoff` (the end as filed, its rank
and cue, its pin or why not, a refused end's area marked `approx`), `guess`
(DoorDash's map label, `approx`), `planner` (the stops counted), `drive` (the
odometer's miles since the Took and to the pickup, the fixes counted, the
refused ones, the gaps), `money` (the card's pay over the minutes and the
miles, worked out as `tools/shift_report.py`'s `rates` does, and only for a
delivery's end), `pinning` (the drop row's words), `with` (the orders carried
beside it), `snaps`, `flags` and `missing`. Text is cut at 120 characters,
lists at eight, null fields left out: about a kilobyte. A Drop the GPS goes on
finishing writes its row when the watch ends, the record kept in
`finishing.json` meanwhile, so the row's end is the stop the GPS saw; an Undo
inside the watch takes the record back with the order. A restart mid-order
keeps everything holding.json holds; what was only memory — the odometer at
the Took — is counted from the restart and said so in `missing`. Stamped when
written (`at`, and `seq` for the sync), its end in `times.ended`. Nothing reads
it to decide anything; the offers page shows it and the shift report prefers
it. The sync carries it like any row with an id and a seq, and the NucBox's
copy, which never rolls, keeps every one.

**What the app paid for it, afterwards** (the owner, 7 Nov 2026: "compare what
uber actually paid compared to the expected pay of the order" ... "Can it
automatically figure out which order it belongs to in the journal?"). The
offers page's **Add earnings screenshots** posts each screenshot of Uber's
Earnings Activity to `POST /api/earnings/shot` (the picture is the body; PNG,
JPEG or WebP, said on its first bytes; 12 MB at most, `EARNINGS_SHOT_MAX`; 60
kept at once, `EARNINGS_SHOTS_MAX`). server.js keeps it as `<id>.shot` in
`earnings/` beside the journal (0600 in a 0700 folder; gitignored), reads it
with the `tesseract` command (`--psm 4 -l eng`, one OpenMP thread; `TESSERACT`
names another binary) and `earnings.js`, keeps what it read as `<id>.ocr`, and
for every trip on it writes or updates one `kind: "earning"` row: `key` (app,
day, Uber's time, the pickup's name), `date`, `startedAt` (the right-hand time, the trip's start; `finishedAt` in rows written before 13 Nov), `amount`, `tip` (a
figure, `"processing"`, or none) and `tipStatus`, `base`, `type`, Uber's
`minutes`, `seconds` and `miles`, `pickup` {name, the bracket} and `dropoff`
{street, town} (none with keepPlaces off), `history` (each change of amount or
tip with when it was seen), `shots`, and `match`: `matched` (by the matcher),
`picked` (by the driver), `needs` (with the top three `candidates`) or `none`
(no order on file), with the order's `offer`, holdId, Took and end, the card's
pay, and whether it was an order record or a run rebuilt from took/drop rows.
The newest row of a key is the trip; the sync carries it on `[kind, id, seq]`
as it carries every row. A screenshot scrolled past the day's heading takes
the day of the upload it came in (`batch`). `GET /api/earnings` answers with
the trips, whether tesseract is installed and the command that installs it,
and how many screenshots are kept and waiting; `POST /api/earnings/pick`
files the driver's pick, `/reread` reads what is waiting and matches the last
60 days again, `/rematch` {day} matches one day again with nothing re-sent,
`/forget` deletes the pictures that have been read. An upload's `?day=` files
it under a past day picked on the page (a screenshot whose heading says
another day is filed there with a warning); `GET /api/earnings?day=` answers
one day with its card-against-actual summary, and every answer lists the
days with earnings and their counts. How a trip
is matched — its start against the card's first sighting or Took, its finish (start plus Uber's minutes) against a delivery's end, the restaurant, a chain's
corner against the pickup's door, the dropoff's street, Uber's miles against
the odometer's, its pay against the card's, the app's clock offset found from
the day — is
written out at `score` and `matchDay` in `earnings.js`. Nothing the rig
decides reads any of it.

**On the NucBox**, where the owner uploads, reading needs tesseract and the
NucBox may not have it; the offers page says so and how. One command:

```sh
sudo apt install tesseract-ocr     # then "Read again" on the offers page
```

Screenshots uploaded before it was installed are kept and read then.

**What it cost the bar of controls.** Two of the six are conditional — "Took
$8.04" with an offer on the record, "Drop" with an order in the car — so with
both up the bar goes from five buttons to seven, and measured across every panel
this ships on, not one has room:

| panel | bar | seven buttons |
|---|---|---|
| 1280x800 | 804px | 107px each — "Took $12.45?" wants ~110 |
| 1024x600 | 662px | 88px |
| 800x480 | 559px | 71px — "Set box" wants 78 |
| 480x320 | 280px | 34px |

The bar is narrower than the window on all of them because the phone picture
sits beside it, which is how a first attempt keyed on the *window* read 800px,
decided there was room, and clipped four labels on the one screen this thing is
bolted to. So there is no width threshold: with both conditional buttons up, the
two links that lead somewhere else — the keypad and the offer log, both read
parked — stand down, and the five used while the car is moving stay. The layout
suite measures the bar in all three states and holds the crowded one to clipping
nothing the six-button bar did not already clip.

### Two figures the phone wrote differently from the rig

Both found by an audit fleet pointed at the seams between the two ports, and
both verified by running the real code before anything was changed.

**A pair that loses money could not be written down.** Every money figure on the
driving screen goes through `rateText()`, which puts the minus in FRONT of the
dollar — "$-16" is a dash at a glance from the driving seat. The stack line was
the one formatter that did not, and being a range made it worse: `'$' + lo +
'–' + hi` on two negatives is `$-16–-31`, an en dash wedged between two minus
signs. Measured on a real shape (two long cheap jobs, 62c/mile eating them):

    + $-16–-31/hr with the one you have, over 55–105 min

And the range is backwards. `worst` divides the pair's money by the LONGER time
and `best` by the shorter — above zero that makes `worst` the smaller number,
below zero it reverses, because dividing a negative by a smaller number makes it
more negative. So the low end printed first was the larger of the two. Both ends
now go through a signed formatter, ordered by value, separated by the word "to"
rather than a dash that cannot survive a minus beside it.

**The phone wrote its money unrounded.** `rpi/journal.py` puts `perHour`,
`grossPerHour`, `perMile` and `cost` through `_round` at two places and
`billedMinutes` at one. `journal-client.js` put them through nothing. The same
field, written by the same project, into the same file, under two rules — and
the second rule was *absent* rather than different, which is the shape that
drifts without anybody noticing. On one card ($8.83, 23 min, 4.6 mi) the Pi
wrote `19.43` and the phone wrote `19.434782608695652` into the column beside
it. Both pages round for display, so the only place a person meets it is the CSV
the README calls "a CSV of everything", and anything that later groups or diffs
on those values gets two populations that never compare equal.

**The interesting part is the guard, which took three tries to make testable.**
Rounding has to leave a missing figure alone, and on a card with no distance the
verdict's `perMile` is `undefined` — so arithmetic on it gives NaN, and *NaN
serializes to `null`*. A row carrying NaN therefore reads on disk exactly like a
row that honestly had no distance. The first check compared the serialized value
to `None` and passed over both, which made the guard look like dead weight; the
mutation run is what said so. The check now reports the TYPE across the browser
boundary, which is the only thing that can tell them apart. Eight mutants, eight
caught.

Two fixtures had to be built rather than reused, for the same reason as ever: a
card with whole minutes cannot tell a rounded one-decimal field from an
unrounded one, so the billed-minutes check needs a shopping allowance (7 items
at 25 seconds bills 25.9166… minutes), and the missing-figure check needs a card
that names no distance at all.

### The rig invented two offers out of screens that were not offers

272 real cards arrived from the owner's own rig — every row carrying both what
the parser concluded AND the raw OCR it concluded it from, which makes the whole
export a ground truth the parser can be re-run against.

The payout is read reliably: a re-parse of all 272 texts disagrees with the
stored `pay` on **zero** rows. What is not reliable is knowing when there is no
offer on the screen at all.

**Uber's route planner, read as a $120 ACCEPT.**

    Drive i & x
    a 8 50 min $ 50 min $120
    5 min (2.3 mi)
    @ Add stops < Share o

$120 over 105 minutes — three "legs", 50 + 50 + 5 — at $68.18/hr, `state: go`,
green, `suspect: false`, no doubt at all.

**DoorDash's idle screen, read as $376.50/hr.**

    $12.55
    This dash
    Hong Kong Chinese
    Finding offers.
    You're in a good place to wait for offers
    Zone offer wait
    1-2 min

The dash's takings so far became the payout and the zone's *wait estimate*
became the job's duration. The app is saying, in so many words, that it has no
offers.

Neither is catchable by the numbers. $68/hr is an ordinary rate; $12.55 is under
the flat pay cap `doubt()` applies below ten minutes. And a positive test — "a
real card says Accept, or Guaranteed, or Pickup" — is not available either: **79
of the 272 carry none of those**. They are ride offers that read as a payout, a
rating and two legs, so demanding an anchor would refuse a third of the real
traffic.

What is left is the app's own furniture. `NOT_AN_OFFER` holds two phrases — `add
stops` and `finding offers` — each the only evidence against its own phantom,
each appearing on no genuine card in the 272. A card offering a job does not
announce that it is looking for one.

Four phrases were written first. Mutation testing showed two of them earned
nothing: the idle screen was already caught by `finding offers` without them, so
they went, and the comment that would have claimed each was necessary went with
them. Seven mutants, seven caught, across both ports.

**Withheld, not dropped.** It is a `doubt` reason like the others: the row is
written, `suspect` is set, it is in none of the figures, and the panel says NOT
AN OFFER instead of a rate. If this rule ever fires on a genuine card it costs
one verdict the driver can still read off the phone — where refusing to parse
would lose the row and leave a hole nothing could account for later.

Three of 272 cards change. All three are phantoms. All three previously produced
a confident verdict.

**A third screen, and this one is refused at the figure.** The app's zone prompt
reached the panel five times in the owner's week of 1,166 offers:

    GA: Harrowen North
    Switch to this zone
    with peak pay!
    +$1.00/order until 8:20 PM
    Avg. offer wait
    1min
    Don't switch

The bonus became the payout and the zone's average wait the job's duration: $1
over 5 minutes at $12.00/hr PASS, $1 over 3 at $20.00/hr twice, $1 over 1
withheld as `time`, $2 over 11 at $10.91/hr — each journalled as an offer and
counted in its day. `PAY_IS_PER_ORDER` refuses the figure the way
`PAY_IS_A_DURATION` refuses a route time: a payout is never glued to a unit,
and `/order` is one. It is the only money on all 29 frames of the five prompts
and on no other frame or text of the week, so the prompt is left with no payout
— no verdict, no offer row, the panel still saying WAITING FOR AN OFFER, which
is what the app is doing. The line under it says `no pay read — box may cut it
off`, because the wait's minutes did read and the panel cannot tell a prompt
from a card whose payout the box cut off (see `noVerdictSaid` in `live.html`);
it claims no card, and names the one thing to check if there is one.

One anchor, and it is not widened for misreads nobody has seen. `/order` read
cleanly on all 29 frames. Nothing else on the week's 5,491 frames prints a unit
after a slash, so there is no other printed slash to learn this reader's
mistakes from. The eleven other places a figure is followed by a slash and a
letter are stray glyphs, and one is a real payout: `$20.02 /` over
`Guaranteed`, row 997. A looser pattern, a dollar figure, then up to four
characters of anything, then `order` (with `0` for `o` and `3` for `e`),
matches the same 34 texts in the week and the corpus and nothing else. If
`/order` ever misreads, the prompt comes back as the old $1 or $2 offer. That
frame will be the evidence for a wider rule, the same way `NOT_AN_OFFER` takes
a new phrase only when a card arrives that needs it.

Refused rather than withheld, and the reason above does not apply here: that
rule matches a screen's words, and a screen's words can sit over a real card.
This one can only ever take away a number that was not a payout. The fourteen
real offers that week under a "Busy + Peak Pay" banner print no amount and no
`/order`, and none of them moves; seven are in the shared corpus to keep it so.
Replayed over the whole week in both ports, five rows move — the five prompts —
and nothing else.

It does not vanish either. `parse()` says `promo: true`, and the loop writes a
`kind: "promo"` row — `id`, `seq`, `at` and the reading as it was read —
instead of filing the prompt as the screen that followed a card, and drops that
card's screen slate (see "Not the app's zone prompt" above). It is not written
again while the last prompt written had the same bonus running to the same
time and is under five minutes old. That is compared with the last prompt only,
so a prompt that comes back after a different one is written again. The end
time is part of the key because the bonus alone does not tell two prompts apart:
rows 74 and 100 are both Telby at +$1.00/order, 10.8 minutes apart, one until
5:29 PM and the other until 7:29 PM. Collected, synced, read by nothing.

### What a read really costs

The same export settles a number that had been estimated rather than measured.
`READ_SECONDS` was 0.75, derived in a comment as *"the owner's own shift recorded
a median of 1517ms before the engine stopped being thrown away per read, and
that change measured 2.12x on a development machine: 1517 / 2.12 is about
715ms"*. A development machine is not a Pi 4 that is also drawing a dashboard,
and the speed-up did not arrive on the rig:

    min 390   p25 1405   median 1846   p75 2636   p90 3657   p99 4812   max 5915

**99.3% of real reads are slower than the 750ms assumed**, and every piece of
arithmetic hanging off it was optimistic.

It was also one constant doing two jobs. *Typical* is for duty cycle — what
share of the verify beat is spent re-reading a card that is not changing — and
the median is the right statistic for that. *Worst case* is for the driving
page's staleness window, and a median is precisely the wrong statistic for a
bound, because one read in two is slower than it. So there are two now:
`READ_SECONDS` (1.85, the median) and `READ_SECONDS_SLOW` (3.7, the p90, with
the measured max of 5.9 written down beside it).

Two things followed. The page's verdict window was 12s against an honest healthy
gap of 6.0 + 3.7 = 9.7s — it was sized for 6.75s and left 2.3s of slack where it
meant to leave most of the gap again. At the worst read measured, a perfectly
good verdict came within **90 milliseconds** of being dimmed as stale, on the
hardest card, which is the one a driver most needs to trust. It is 16s now.

And the suite's claim that "the ceiling spends about a tenth of the time
reading" was true about a constant and false about the rig: the real figure is
31%. The check states the measured band now. Getting that third back means
raising `VERIFY_MAX`, which lets a *replacement* card sit unread for longer —
money against CPU, and a trade that belongs to whoever drives the rig rather
than to a test file.

### A leg the window had, thrown away; a destination the card refused, invented

Both from the audit fleet, both verified by running the real code before
anything was changed, and both in `accumulate.py` — the module that turns
several half-read frames into one offer.

**The union of legs was capped by a bound pointing the wrong way.** The comment
read: *"No frame of a real card lists more legs than the card has, so the most
any single frame reported is a ceiling on the union."* The first clause is true
and the second does not follow from it. If every frame sees at most N legs, N is
a **lower** bound on what the card has — and it was being used as an upper bound
on what the union may keep, which throws away real legs in precisely the case
this module exists for: the card no single frame ever read whole.

Measured on a $16.05 two-leg ride card read three times — trip leg alone, then
away leg twice — the window held both legs and the merge returned only the away
leg: **$188.64/hr on a card worth $32.47/hr**, drawn green. The frame that
produces it is the one the pipeline locks on, two identical reads being what
locking means. A note appears beside it (`whole: false`), but `rate()` still says
ACCEPT and `scan_pi` writes the row on `ready and locked`, not on `whole`.

The cap is counted per KIND now. An approach leg and a trip leg are different
things — the card's own wording says which — so a union holding one of each is
not evidence of a misread, while an invented leg still lands in the same kind as
its neighbours and is outvoted there. The suite's own check used to assert the
old behaviour, with a comment conceding the cap "cannot tell that case from this
one". It can now. Six mutants, six caught.

**And the merge invented a destination on a card that refused to give one.** The
comment there was mine, from earlier in this same session: *"the per-frame
refusal has already done its work: a frame that saw 'Customer dropoff'
contributed no dropoff to `self.places`"*. That is false. `self.places` is
`find_places()` output, which carries no refusal; the refusal lives in
`find_dropoff`, behind the `text` the merge deliberately withholds.

Withholding the text is still right — `find_dropoff` searches it for each place,
and the merged text is ONE frame's while `places` is the union of all of them, so
a place another frame contributed is not in that string at all. What was missing
is that the refusal has to travel separately. It is a union across the window
now, like the places are, and for the mirror-image reason: a frame that missed an
address is not evidence there was none, and a frame that missed the refusal is
not evidence the card named somewhere.

Reachable, and demonstrated: a delivery card reading "Customer dropoff" whose
crop caught a street off the map behind it parses per-frame to `dropoff: None`
and merged to `'Lake Dr SE, Harrowen'` — a destination the card explicitly
declined to give, written to the journal, pinned on the map, and handed to
`sameArea()` as the answer to whether a second job sends the driver backwards.

### A check that fired one run in four with nothing wrong

Chasing the leg fix turned up a suite failure that was not the leg fix. The same
check fails at HEAD, once in four runs under load, and it is worth writing down
because of *why*.

`test_scan_pi.py` asserted that "a card that never reads whole stops being
re-read every half second", as a rate: reads per second over the stretch after
the resample burst. The drive produces 12 reads, of which **exactly one** lands
after the settle mark. A rate computed from one read is not a rate — it is the
question "did that read land more than 0.83s after the mark", and the answer
moves with how busy the machine is. Under load the drive stalls, the last read
lands earlier, the span shrinks, and the rate goes *up* through the threshold.

The fault the check exists for is a shape, not a rate: each read inside the
burst used to push the burst's end four seconds further out, so a card that never
reads whole was re-read every half second for as long as it sat on screen. With
that bug the reads spread across the drive; without it they bunch at the front
and stop. That is a ratio of two counts, which no amount of load can move.
Mutating the real arming condition now gives 9 of 22 reads after the burst
against 1 of 12 when healthy — a shape, with room either side of it.

A check that fires when nothing is wrong is worse than no check, because it
teaches whoever reads it to skip the line.

### Searching near where the car actually was

The driver's own words: *"usually the pickup/restaurant is the closest one to
me"*. That is exactly the question a geocoder cannot answer and a coordinate
can. Handed "Chipotle" it returns a Chipotle; handed a misread street it returns
a real street somewhere; both come back with the same confidence.

So `rpi/gps.py` is now wired in. `--gps HOST[:PORT]` on the scanner, and every
offer row carries `lat`, `lon` and `gpsAge` — where the car was when the card
came up, and how old that fix was — and beside them `gpsErr` and `gpsMode`,
what the receiver said about that fix, and `gpsOk`/`gpsWhy`, the one GPS
gate's answer (see *A USB receiver on the Pi* below). Absent whenever it is not
known, which is most rows: no `--gps`, no answer, or a fix over twenty seconds
old all produce the same honest nothing. `"keepPlaces": false` drops all seven
along with the places.

**It is off until you pass it, and `npm start` does not pass it for you.** The
server spawns the autopilot, which hands anything it does not recognise down to
the scanner, so the whole route is one environment variable:

```sh
SCANNER_ARGS="--gps 127.0.0.1" npm start      # gpsd and a USB receiver on the Pi
SCANNER_ARGS="--gps 100.x.y.z" npm start      # or a phone's Tailscale address
```

gpsd and the phone's GPS server apps both listen on 2947 and the port can be
left off. Under systemd it goes in the unit's `Environment=` line, next to the
other `SCANNER_ARGS` flags; on the owner's rig it is the `SCANNER_ARGS` line in
`Start.sh`.

Without it nothing is broken and nothing says so either, because there is
nothing to say: rows carry no position, `map.html` searches on the typed hint
the way it always did, and **◍ Where you were** draws nothing and reports "none
carry a position". That last sentence is the one to look for when the feature
seems to be doing nothing — it is the page saying the rows never knew, not the
page failing to draw them. The scanner's start row in the journal says which
it was (`gps: false`). *With* it, a fix that stops arriving is said on the
driving panel and written to the journal — see *Keeping the phone's position
coming* below.

`map.html` then searches each place inside a box around where the car was, using
Nominatim's `viewbox` with `bounded=1`. Sixty miles: generous enough that no
real delivery is refused, tight enough that the nearest street of the same name
in another state is. A place is boxed **only when the rows that named it carried
a position the GPS gate passed** (`gpsOk`; a refused one is counted on the
status line and not used) — the middle of the whole range was tried as a
fallback and deliberately dropped, because on a journal where only the last week has
positions it would box a place from eight months and two cities ago to last
week's metro and refuse it.

**Three things went wrong writing this, and all three were caught by the checks
rather than by reading it back.**

A box that refuses everything would lose pins to a feature meant to gain them.
So a place its own box refused is asked again without one, and what comes back
is judged by the stray test like anything else. The first version did that
retry *inside* `lookup`, which sent two questions back to back under a rule of
one per second — measured against the suite's stub at 3ms apart. Being blocked
by Nominatim would stop this page working for everyone who pulls the repo. The
rate limit is now a property of the page rather than of one loop: a single
`paced()` wrapper waits *before* a request based on when the last one went out,
which also removes the "except the last one" special case that a sleep-after
needs.

The box has to be longitude-first (`left,top,right,bottom`) and it must not be a
square of *degrees* — a degree of longitude at 34°N is about 57 miles against
latitude's 69, so equal degrees draws a box a fifth too narrow in the direction
this driver's metro is widest.

And the cache key has to carry the box, or the wide answer overwrites the
bounded one and the anchoring silently stops applying from the second run
onward.

Seven mutants, seven caught — but only after the fixture was changed. The
original one never made a box refuse anything, so the retry, the enforcement
and the cache key were all unexercised and three mutants sailed through. The
fixture now gives the offer whose street was misread a position near Tellmoor,
so its Idaho answer is refused by its own box, asked again wide, and drawn red
as a stray. That is the whole feature in one row.

### Asking the phone where it is

The Pi has no clock, and it had no GPS until the USB receiver below. The phone
in the mount has both, and a GPS server app on it hands them out over TCP on
port 2947 — gpsd's port — to anything that asks. `rpi/gps.py` is the thing that
asks, and gpsd on the Pi answers it the same way.

It is worth having because the geocoder is the weak link in everything this rig
says about *where*. Handed "Chipotle" it answers with a Chipotle; handed a
misread street it answers with a real street; both come back with the same
confidence and neither is necessarily in the state the driver is in. A
coordinate taken at the moment the card was read turns all of that from a guess
into a lookup bounded to where the car actually was.

Try it before anything depends on it:

```sh
python3 rpi/gps.py --from 100.x.y.z:2947
```

That address should be the phone's **Tailscale** one rather than its hotspot
one — the hotspot's DHCP address changes and the tailnet's does not, so the
same command keeps working when the rig is on wifi at home.

**Most of the file is about not answering.** A rig somebody drives with cannot
afford a position that is confidently wrong, and the phone's app runs on a
timer — the one this was written against showed "Runtime Left 4:48" — so it
stopping mid-shift is not an edge case. A fix older than twenty seconds is
therefore NO fix, `fix()` returns None, and None is always available and always
honest. The reader is off unless asked for, never blocks the scan loop, never
holds a lock across the network, and reconnects quietly for ever.

**The clock is the trap.** The Pi boots in 1970 and leaps forward when NTP
answers, so the GPS's own timestamps cannot be compared against the Pi's wall
clock to decide freshness — the two disagree by decades at boot. Staleness is
measured entirely against the local clock: when we received the line, against
what the local clock says now. Both readings come from the same clock, so its
error cancels and the answer is right while the rig still thinks it is 1970.
A clock that jumps *backwards* mid-shift yields a negative age, and negative is
refused too rather than reading as fresh.

*The same clock was not enough, and the local clock is now the monotonic one.*
Both readings came off the wall clock, so the error cancelled only until the
wall clock moved between them — which NTP does once, by decades, at the start
of every shift. Measured: a fix taken at boot, the app stopping, NTP arriving,
and the fix was 1,791,454,807 seconds old. Close to harmless while the only
reader was `fix()`, which refuses anything over twenty seconds and is put right
by the next sentence a second later; the driving panel now prints the age as
*GPS: no fix for N min*, and N would have been 29,857,580.

**Two protocols, because port 2947 is not a promise.** Real gpsd greets with a
JSON VERSION banner and says nothing until it is asked to WATCH; several phone
apps take the same port and simply push NMEA at whoever connects. Both are
handled, and which is in use is decided by what arrives rather than by a flag.
The WATCH command is sent only after a gpsd banner has actually been seen, so
an app that merely borrowed the port is never sent something it did not
advertise.

`rpi/test_gps.py` is 139 checks and weighted the way the risk is — a little on
parsing a good sentence, most of it on refusing to produce a number. It runs
against a real socket on a real port, because the framing, the threading and
the reconnect are the parts most likely to be wrong and a stubbed transport
would check none of them; only the clock is faked. Seventeen mutants, seventeen
caught, including every one of the refusals: Null Island, a latitude past the
pole, an RMC the receiver marked void, a GGA with quality 0, a sentence that
fails its own checksum, knots stored as metres per second, `ddmm.mmmm` read as
a decimal, a boolean where a latitude should be, a sentence split across two
packets, a sender with no line endings at all, and a stopped reader still
showing a green light.

### Keeping the phone's position coming, and hearing when it stops

**0 of the 1,166 offers on the owner's week carry a position.** Nothing on any
screen said whether that was a rig never given `--gps` or a phone whose GPS app
had stopped — the two wrote identical rows. Both are now said, and the route
to a position that lasts a shift is this:

1. **On the rig**, `SCANNER_ARGS="--gps <the phone's address>"` (see above for
   where that goes under `npm start` and systemd). The port is 2947 unless the
   app says otherwise.
2. **On the phone**, a GPS server app that listens on TCP port 2947 and speaks
   either gpsd's JSON or plain NMEA — `gps.py` takes both and tells them apart
   by what arrives. It has to run **without a time limit**: the app this was
   written against showed "Runtime Left 4:48", which is a free tier stopping
   itself, and that is the ordinary way a shift loses its fix.
3. **Samsung's battery rules**, on the Fold6 or any One UI phone: Settings →
   Apps → the GPS app → Battery → **Unrestricted**, and Settings → Battery →
   Background usage limits → **Never sleeping apps** (*Never auto sleeping
   apps* on some versions) → add it. One UI puts background apps it judges
   idle to sleep, and a server app nobody is looking at is exactly that. Give
   it location *Allow all the time*, with precise location on.
4. **One network.** Put the Pi on the phone's own hotspot, so the stream
   crosses the car and not the internet. With the Tailscale address,
   `tailscale ping <phone>` from the Pi should answer *via* a local address;
   *via DERP(…)* means it is being relayed through a server elsewhere, which
   is slower and is gone whenever the phone's data is.
5. **Check it before driving**: `python3 rpi/gps.py --from <address>` prints
   positions, or says why there are none.

**What the rig says when it stops.** On the driving panel, on the connection
row beside *scanner reading*:

| the row says | when |
|---|---|
| *GPS: no fix for 12 min* | a fix arrived and none has since — gps.py calls a fix stale at 20 seconds, and the rig waits a further minute (`GPS_HOLD`) before saying so, so a hotspot stumble is not news. Minutes rounded down. |
| *GPS: no fix since start* | `--gps` was given and nothing usable has arrived in the minute since the scanner started — the app not running, the wrong address, or an address that would not parse |
| *Pi under-voltage*, *Pi temp limit 85°C* | `vcgencmd get_throttled` says it is happening **now** — one word, the cause, which is the one with a remedy: the power lead, or shade. The temperature beside every word but *under-voltage*, whose remedy it has nothing to do with: beside it, on the 3.5" hat, it pushed the GPS's "min" off the end of the row |
| nothing | the fix is good, or there is no `--gps` at all |

Nothing for a rig run without `--gps`, on purpose: that is a choice, and a line
saying so on every glance of every shift would be furniture — the reason
*Offers are NOT being saved* says nothing under `--no-journal`. The choice is
recorded instead, on the start row below. Nothing for a working GPS either:
"GPS ok" at every glance is a word the driver learns to skip, and then skips
the one that is not ok. The Pi's temperature on its own is never a warning;
the firmware has its own limits and the row repeats them, it does not invent
one. (Under-voltage now is drawn on that row as the chip **LOW POWER**, live.html heatNote.)

**And in the log, a power loss** (the 7 Nov 2026 shift, an unclean reboot in
the car that only `last -x` showed). The scanner logs `WARNING: the Pi reports
under-voltage now (vcgencmd get_throttled) — check the power lead and the
car's socket` the first time each throttle word appears, now or since boot,
and never again for it; and its health line carries `power: under-voltage now`
(or `since boot`, and any other word beside it) only while one is set. The
server keeps `run-state.json` beside the journal — marked started at start,
stopped on SIGTERM (what systemd sends at a shutdown) — and a start that finds
the last run never stopped says, under the banner, `previous boot ended without
a shutdown (power?)` when the kernel's boot id has changed, or that the
server's previous run this boot ended without a clean stop when it has not.

**In the journal**, `kind: "up"` rows, written only when something CHANGES:

| `about` | `state` | written |
|---|---|---|
| `rig` | `start` | as the scan loop starts, with `gps` (whether `--gps` was given) and `uptime` (seconds since the Pi booted) |
| `rig` | `stop` | on a clean exit — ctrl-c, the supervisor's SIGTERM, the display window closed |
| `rig` | `restart` | the scan loop has gone quiet so the supervisor restarts it, with `why`: a read stuck past `READ_STUCK_S`, or a stalled camera (at most once in `STALL_AGAIN`) |
| `phone` | `gone` / `back` | the camera has not found the screen for a minute (`PHONE_HOLD`) / it has again |
| `gps` | `ok` / `stale` / `lost` | the same words the panel reads, settled the same way, with `ageSeconds` and gps.py's own `why` |
| `camera` | `stalled` / `dark` / `seeing` | the same picture byte for byte as one of the eight before, for `STALL_SAY` / nothing the gain counts as a lit screen in the box for `PHONE_HOLD`, with nothing tracking the corners, and `bright`, what it read — not "no phone", which a dim one reads the same as / either of those over — see the next section |

**A start with no stop before it marks a run that ended without one** — a
crash, server.js's SIGKILL of a wedged camera, or the Pi losing power — and
its `uptime` says which: a start soon after boot is the Pi going down, one
hours into its uptime is the scanner. server.js's `fell` and `wedged`
counters say the same things and start again at nought on every restart; these
are in the one file that is kept. Every change carries `forSeconds`, how long
it had already lasted when written, so a `gone` says when it really began.

Each row's `at` is the clock's, untouched, and its id is `up-<run>-<n>`: a
random token for the run and the row's number in it. Not `up-<at>`, which is
what it was: keeping those apart pushed `at` past the run's last row, and after
NTP stepped a fast clock back seven hours a GPS gone stale three hours later
was stamped 3.98 hours from when it happened — and, replayed, two boots that
reached the loop in the same millisecond before NTP both wrote `up-25123`, of
which the copy at home keeps one. `n` orders a run's rows
when the clock cannot. `doctor.py`'s *stamps run forwards* sets these rows
aside: the start row is written at every boot, which after a power cut is on
fake-hwclock's restored time, earlier than the shift before, and it failed that
check after every such boot while blaming the offers before it.

No row for a quiet stretch, ever. A row every quiet two minutes was proposed
and refused — see `worth_recording` and AUDITS.md — and a phone glanced at for
twenty seconds, or a fix lost for thirty, is not a row either: bad news has to
last its hold, good news is written at once, so however the phone or the GPS
flickers, each costs at most two rows a minute. Nothing about the phone is
written with nothing tracking it (`--no-track`, or a box drawn by hand); there,
the camera's `dark` row is what says the box went too dark for the rig to be
sure of seeing a card arrive in it.

The `seen` rows — still one per two-minute window **with cards in it** — now
carry the rest of that window's health line too: `reads`, `failed`,
`complete`, `noPay`, `clipped`, `medianMs`, `tooDim`, `tooBright`, `corners`
and `relocks`, the run's `repeats` (see the camera section below), and the Pi's
`cpuC` and `throttled`. Each Pi figure that cannot
be read is null **beside its reason** (`cpuCWhy`, `throttledWhy`), so a machine
with no `vcgencmd` — anything that is not a Pi — is not mistaken for a Pi that
never throttles. `/api/status` carries the last
heartbeat as `beat`, with its age, so the status link beside the connection dot
can say all of this too.

All of it is collection. Nothing divides by these rows and nothing reads them
into a verdict.

### A USB receiver on the Pi

The phone-free route is on the owner's rig now: a VK-162 (a u-blox 7) on the
Pi's USB, gpsd reading it, and `rpi/gps.py --from 127.0.0.1` reading gpsd —
verified there, on the rig.

**What it was seen to do.** gpsd 3.22 on Raspberry Pi OS opened it with
`"driver":"u-blox"`. Indoors, its TPV lines carried mode 3, `eph` 27.8 m,
`epx` 17.8, `epy` 12.8 and `ecefpAcc` 15.7. Whether gpsd's u-blox path reports
this receiver's own accuracy as `eph` or works it out from HDOP has not been
measured here.

**What it then did, which was wrong for a whole shift.** The latitude and
longitude this file used to call a parked static hold were not one. Under
gpsd's binary mode (`"driver":"u-blox"`, PROTVER 14.00 — a u-blox 7, which has
no NAV-PVT) the TPV's `lat`/`lon` **froze**: five consecutive TPVs a second
apart carried the same nine decimals while the same lines' `ecefx`/`ecefy`
moved (+0.11 m and −2.65 m), and an hour and a half of driving later the
heartbeat still carried that point, 0.6 s old, `gpsOk` true, `gpsErr` 16.8 —
so every position the panel showed or an offer stamped was the boot position,
dressed as a fresh good fix. The ECEF on those lines, which is the receiver's
own live solution (NAV-SOL), lay 3,049 m west of the frozen lat/lon. The likely
cause is that gpsd's lat/lon come from NAV-POSLLH and the receiver, as gpsd
configured it, was not sending that message, while NAV-SOL kept coming;
"likely" because the UBX traffic itself was not captured.

`gps.py` now defends against it twice, in the one gate. A TPV that carries
`ecefx/y/z` has its lat/lon worked out from them too, and when gpsd's pair is
more than 50 m from them (`ECEF_AGREE` — a working receiver's two agree to
centimetres) the ECEF position is used, marked `source: "ecef"` with a note,
gpsd's pair kept beside it. And a lat/lon that stays bit-identical for more
than 5 s while the TPV's speed or ECEF velocity says over 2 m/s, or its ECEF
has moved over 25 m, is refused as `frozen`: the panel's map says "GPS stuck
on one spot" rather than drawing a dot where the car was minutes ago. A car
parked in a real static hold — position still, ECEF inside its jitter, speed
near zero — is not refused, because it is right. The reasoning for each figure
is at `FROZEN_AFTER` in `gps.py`.

**The cure at the source is `-b`.** gpsd's `-b` (read-only, "broken-device
safety") stops it switching the receiver into binary, so the VK-162 stays on
the NMEA it powers up talking, and gpsd's lat/lon come from GGA/RMC, which a
u-blox 7 sends by default. A receiver gpsd has already switched stays switched
until it loses power: after adding `-b`, **unplug the receiver and plug it back
in** (or reboot with it unplugged) so it comes up in NMEA again, then check
`gpspipe -w -n 10` shows `"driver":"NMEA0183"`, not `"u-blox"`. One thing
changes with it: on the NMEA path gpsd's `eph` is its own HDOP model (HDOP ×
19 m, measured in the design study), not the receiver's figure — the gate's
`FIX_ERR_MAX` of 50 m still applies to it, and 50 m is HDOP 2.6 or better.
NMEA TPVs carry no ECEF, so the frozen-position check is the defence that
remains there.

**Setting it up on the Pi:**

```sh
sudo apt install gpsd gpsd-clients
# /etc/default/gpsd
DEVICES="/dev/ttyACM0"
GPSD_OPTIONS="-n -b"       # -n: keep reading with no client, so a fix is warm when the scanner asks
                           # -b: never switch the receiver to binary, whose lat/lon froze (above);
                           #     unplug and replug the receiver once after adding it
USBAUTO="true"
sudo systemctl restart gpsd
# ModemManager, where it is installed, opens new /dev/ttyACM* devices to see
# whether they are modems, and the receiver is one of those. The rig has no modem:
sudo systemctl disable --now ModemManager
gpspipe -w -n 10           # what gpsd hears: look for "class":"TPV" with "mode":3
python3 rpi/gps.py --from 127.0.0.1    # what the rig makes of it, gate and all
```

Then `SCANNER_ARGS="--gps 127.0.0.1"` in `Start.sh` (or the unit's
`Environment=` line) — the same flag as a phone, at gpsd's address.

**Logging shifts, beside the scanner and never instead of it:**

```sh
mkdir -p ~/gpslog
gpspipe -w -uu -o ~/gpslog/$(python3 tools/gpslog_name.py).jsonl
```

`-uu` stamps every line with the Pi's own clock, which is what lets a log line
be put beside a journal row.

**The name is the GPS's minute, not `date`'s.** The Pi has no real-time clock:
after a reboot it runs from the time saved at shutdown until NTP answers, and
on the 26 Oct shift every log named off `date` was named for that stale minute
(`2026-10-26_1526` began at 17:38). `tools/gpslog_name.py` waits up to two
minutes for gpsd's first fix and names the log by its UTC `time`, in local
time; with no fix by then, by the clock, marked `-unsynced` unless
`timedatectl` says NTP set it (a name the shift report reads for every day,
not for a wrong one). A `Start.sh` that names its log off `date` should use it
instead. The stamps inside still step when NTP answers; the shift report
measures each step against the TPVs' own `time` and moves the lines before it
(tools/shift_report.py, `CLOCK_STEP_S`). The log is raw gpsd JSON and stays on the Pi; it
is what the first week's numbers come from — how often a moving car stays
inside the gate, and where it loses the sky — and nothing on the panel reads it.

**Keeping the logs off the card's free space** needs nothing in `Start.sh`:
server.js runs `tools/gpslog_tidy.py --apply` on `~/gpslog` once each time it
starts (`GPSLOG_DIR` names another directory; `GPSLOG_DIR=` with nothing turns
it off), and says what it did on a `gps logs:` line. By hand:

```sh
python3 tools/gpslog_tidy.py ~/gpslog            # what it would do
python3 tools/gpslog_tidy.py --apply ~/gpslog    # do it
```

Measured on the 12 Oct shift's 14 logs: 5.4 to 9.0 MB an hour while driving,
58.4 MB for the day, 2.7 MB gzipped. The tool gzips every finished log in that
directory — never the newest, never one written to in the last ten minutes —
removing the original only once the `.gz` reads back byte for byte, and deletes
compressed logs older than 60 days (`--days N` to change it). It touches
nothing outside the directory it is given, does nothing on a clock that has not
been set, and without `--apply` only says what it would do. A failure is
printed and exits 1; run from the server, a failure is said once and the
server carries on. A line still in an older `Start.sh` is harmless: the second
run finds nothing to do.

**The shift report, at the end of a shift**, on the rig, one command:

```sh
python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day $(date -d '4 hours ago' +%F)
```

`--day` is the driver's day, which starts at 4am (advice.js's `DAY_STARTS_AT`),
and "four hours ago" is exactly the driver's day now: tonight's shift, past
midnight too, until 4am. A shift that ran past 4am is the day before, named
(`--day 2026-10-16`). It prints the shift's totals first, off the GPS log alone: when the
rig began and stopped logging, when the car left the place the log began
("start", never named or placed) and got back to it, the miles, the minutes
moving and stopped (under 1 m/s), every stop of 4 minutes or more by its time,
length and miles from start, every gap in the log over 60 s, and the count of
orders. Then one row per order, card beside actual, and "Pinning": how each
order's end was pinned for the GPS drop or why not, its pickups pinned, and the
shift's pinned rate (off the drop rows' `end` and `pickups` words). A gap is a cut: the miles
driven in it are not counted (the line says so, and how far apart the fixes
either side are), no stop runs across it, its minutes are neither moving nor
stopped, and a departure seen first after a gap says it may have been earlier.
`--csv` gives the per-order rows only. It prints no address and no
coordinate, recommends nothing, and nothing on the rig decides on it. Where an
order left a record (above) the report reads its end, its pinning and its card
off that row rather than rebuilding them, prints a "Records" line per order
(read and shown, the pickups visited, the door, the odometer, the snaps — no
place), and with no GPS log here takes its miles from the record's odometer and
says so; older days are rebuilt as before. `--csv PATH` writes the **records
CSV** to PATH instead: one row per order with the day, the app, offered, taken
and ended, how it ended, the card's pay, minutes and miles, the minutes it
really took, the GPS miles and where they came from, $/hr and $/mi, the
store, pickup and dropoff in full, and — where an earnings screenshot was
matched to the order — `paid_total`, `paid_tip` (once settled), `tip_status`
and `paid_minus_card` — the one output of this tool with places in
it, because it is the owner's own file (`--to YYYY-MM-DD` for a range of days in
one file). The GPS miles there are a driven-miles record per order, Took to end.
The offers page's **⤓ Download CSV** writes the same columns from the records
alone. There is no
panel button for it, deliberately: the bar holds six.

**Restaurant waits, at a GPS visit or from the stop pattern** (the owner, after
the 7 Nov 2026 shift: "I seemed to spend too long waiting for orders that
reduced how much I could make substantially"). That night's report measured
one store, because a wait was measured only at a pinned pickup's GPS visit and
6 of the 9 pickups were never pinned. Now a pickup with no GPS visit is timed
off the car's first stop of 2 minutes or more after the Took (every fix within
50 m of the first) that is not the order's own door (a stop running into its
end) and not another order's (a stop where another order's pinned pickup had
its GPS visit, or another order ended); on a batch, one stop per pickup in the
order the record lists the stores. Each such wait says "from the stop pattern"
and is counted apart from the visits. The section prints each store with its
waits, the median and the worst; a line per order with its pickup wait, its
card minutes against the clock split into waiting and the rest, and the card's
$/hr against the actual; the shift's minutes at stores and their share of the
time the rig was on; and "what waits cost" over the orders with a wait. A
description, every figure a clock reading less another: no pace, no
approximate point. The server does the same live (`stopWaitsOf`): each order
that ends by a delivery carries `stop: {from, s}` on its record's unvisited
pickups (two times, no place) and the wait joins `store-waits.json` as `how:
'stop'` under the car's stop cell, so the offers page's and the NucBox
report's store waits count them too, with the worst. The `--json` the phone
shows carries the minutes and never the store's name.

```
Restaurant waits (minutes stopped at the store, off the GPS log: at its GPS visit, or from the stop pattern where the pickup had none):
  Example Grill   1 wait (1 at a GPS visit)  median 6.0 min  worst 6.0 min
  Larkspur Tacos  2 waits (2 from the stop pattern)  median 12.0 min  worst 16.9 min
  each order's pickup wait (a stop of 2 min or more after the Took, before its door):
    #1 Larkspur Tacos 16.9 min (from the stop pattern); card 14 min, took 31.6: 16.9 waiting at the store, 14.7 the rest; card $34.89/hr, actual $15.46/hr
    #5 pickup unmeasured: no stop of 2 min or more between its Took and its door that was not another order's
  time spent waiting at stores: 51 min of the 2 h 52 min the rig was on (30%)
```

(Invented stores, the suite's own evening.) A two-minute stop on the way (a
long light, a drive-through queue) is taken for the store, and a store waited
at under two minutes is left unmeasured rather than given a later stop.

**A store's usual wait, on the offer card.** With three or more waits on
record at the card's store (at a GPS visit or from the stop pattern) whose time
of day is within two hours of now's, the panel's address line says "usually
~12 min wait (n=5)" before the pickup: the median in whole minutes and how many
(server.js `storeWaitNote`; it was "waited ~4 min avg (3)" over every hour from
two). Which stores are the old rule's: the name near the card's pickup pin, or
with no pin a name that is not a chain's and is on record at one place. It is
descriptive only: the $/hr, the verdict, the target, the state and the range are
what they would be without it (AUDITS.md, Settled: no re-timing at a pace).

**What $/hr to expect, from the same tool.** `--strategy` adds a short section
after the report: what the day's offers looked like (the panel's $/hr and the
card's $/mi, quartiles and the 90th percentile, and offers an hour with no
order in the car), what the timed orders' cards turned into (actual over card
minutes, GPS over card miles), and, for each line from $10 to $40, what
holding out for cards at that line would have paid per hour on shift — the
curve, its best line and the flat region round it, with its n. With `--to
YYYY-MM-DD` it is that section alone over the range, which is where the curve
starts to mean something (it needs two shift days to be drawn and three for
its interval). Worked out by `tools/strategy.js`, run with `node`, the module
the NucBox report's Strategy tab is drawn from; only orders this report calls
reliable are timed. No place is printed. `--json` carries the whole answer.
The phone's shift page never asks for it, and nothing on the rig reads it:

```sh
python3 tools/shift_report.py --journal rpi/journal.jsonl --gps ~/gpslog --day 2026-10-12 --to 2026-11-06 --strategy
```

**And on the phone, today's so far:** `http://<rig>:8080/shift.html` (◷ Shift
on the route view's bar beside ▤ Offers, and near the top of the offers page)
shows the same report for the driver's day now — the totals, each order's card
against actual and how it ended, and the Pinning section — upright and
read-only. The page asks `GET /api/shift` (`?day=YYYY-MM-DD` for another day),
and server.js answers it by running this same tool with `--json`, which builds
its answer field by field (no offer id, no address, no coordinate) and is
passed through untouched. Run, not ported: the report leans on `gps.Phone.take`
(the one fix gate) and `offer_parser.screen_type`, and a second copy of those
and of the report's gap and stop rules would drift. The answer is kept for
`SHIFT_CACHE_MS` (30 s), a request during a run waits for that run, the child
runs at a lower priority than the scanner, and it is stopped after
`SHIFT_TIMEOUT_MS` (60 s). The GPS half reads `GPSLOG_DIR`, as the tidy does.

**One gate, in one place.** Every fix carries what the receiver said about it
— `mode`, and `err`, gpsd's `eph` in metres — and `gps.usable()` decides once
whether it is good enough to show or compare: a 2D or 3D mode, an error
estimate, at most `FIX_ERR_MAX` (50 m to start; the first week sets it), a
position that is not `frozen` (above), and inside the twenty-second staleness
rule. Its answer travels on the fix as
`ok`/`why` and on every row as `gpsOk`/`gpsWhy`, and nothing downstream asks
again: the map boxes, the trail, the stray test and the panel's detour anchor
all read `gpsOk`. Mode alone bounds nothing — real gpsd made a four-satellite
stream at HDOP 6.8 mode 3 with an `eph` of 129 m — and an NMEA source, which
states no error in metres, is refused as `unrated`. gps.py itself only reports:
a rough fix is still written down, with why it was refused.

**You are here.** The heartbeat carries the newest fix with its quality and
the gate's answer, and the panel's Map view and `map.html` draw it: a dot, a
circle the size of its error, and "±12 m · 2 s old" in the map's corner — grey
once it is older than the staleness rule, and no dot but a reason when the gate
refuses it — "GPS too rough here (±129 m)" for that four-satellite fix. The
map never follows the dot: entering Map view fits the view to include it once,
and `map.html` does the same on its first answer from the rig. A fix that first
turns up after that — Map view entered with none — is drawn where it is and the
view is left alone, because a fit then would pull the map back from wherever
the driver had panned to; ⛶ Map round again, or a reload of `map.html`, frames
it.

**"+N mi out of your way" is measured from the card's own fix.** The scanner
takes the fix once when a card lands and puts it on the offer line beside the
card's figures, and Map view measures from that — where the car was when the
platform worked out the card's own distance — and from nothing else. It used to
be the newest journal row that carried a position, up to twenty minutes old.
The order in the car keeps its card's fix and size too, so where it ends is
checked against its own card the same way. A straight line cannot beat the
road, so a pin farther from a card's fix than that card's distance plus half a
mile is a pin the map got wrong, and the figure is refused with a line saying
so: "wrong pin for McDonald's — 21.8 mi from you, past the card's 9.4 mi" —
the wrong same-brand branch that used to print "+31.3 mi out of your
way" on a 9.4-mile job. The refusal leads, so the 3.5" hat's clamp can only
ever cut the card's figure off the end, never the words saying the pin is
wrong. The pin is drawn red with the same answer, and it is refused whether or
not anything is in the car. Only a card with a printed total or two legs the rig
summed is held against a pin, and never an Early look one: on the one-leg
"$7 Guaranteed · 7.8 mi + 24 min" cards nobody has seen yet whether the figure
counts the drive to the restaurant, so the line says "no yardstick yet" — 584
of the week's 1,166 cards are yardsticks. A card with no fix says "this card
came up without a GPS fix", and one the gate refused says why ("GPS fix on this
card too rough to measure from (±129 m)"). An order in the car whose card the
rig did not keep — a hold saved before the card was — says that, not that it
had no fix. The figure that is left is
straight-line miles, said so on the line, with no minutes and no route through
where the new job ends.

**With the NucBox's search and router set** (`NUCBOX_SEARCH`,
`NUCBOX_ROUTER`; see the main README, *The NucBox at home*), the same disc
does its refusing before a pin is drawn: each place is searched inside its
card's disc on the NucBox's own Nominatim, a pin is used only when one
candidate fits or all that fit agree — never from a list cut at the limit,
never a street for a door, never chosen by the card's town — and the line
says which it was when none is used ("no pin for McDonald's — 2 fit the card
and disagree · within 9.4 mi of you"). The figure becomes road miles from the
NucBox's OSRM, labelled "+N road mi out of your way", over the same three
points and behind every refusal above — still no minutes, still never through
the new job's end, and not at all when it comes out below zero past its
rounding or a point was moved more than 0.2 mi to a road. While the order in
the car's Trip Planner still lists its pickup, both figures are measured
against the run car → that restaurant → its end, the new pickup before the
restaurant or after it, whichever adds less, and say so ("+1.2 road mi incl.
restaurant"); a restaurant with no pin is said, not measured past. A
NucBox that does not answer leaves today's public geocoder and straight line,
and the line's tail says so. With neither setting, nothing here changes.

**With its street index set too** (`NUCBOX_STREETS`), a corner the card prints
("Foothill Trl & Farrowdene Dr") is pinned where those two streets meet inside
the card's disc, and refused when they meet in more than one place there ("no
pin for … — 2 corners fit the card") or nowhere; a street
with no number is its stretch inside the disc, marked at the point nearest the
car, and its figure is the straight line's over the whole stretch — "on your
way" or a range ("+3.7–4.2 mi out of your way") when that is one answer along
it, and otherwise refused ("no figure for … — the street runs 1.4 mi in its
card"), never measured to the mark.

### A rig that was blind for a whole shift, and nothing said so

Measured on the owner's own rig, from its own log: one scanner process ran
from 27 Sep to 8 Oct with no restart — its read counter went from 1092 to 1093
— and made **one read in 814,077 seconds, 9.4 days**, a full shift of offers on
7 Oct among them, with the screen reading 1-2 of 205 in the reads either side.
The heartbeat beat every four seconds, the panel said *scanner reading*, and
nothing was journalled. A restart at 02:38 brought reading straight back.
Whether the phone was out of the mount or too dim to see in it, or the camera's
feed had stalled, is not known, so the scanner now watches for both a dark box
and a stalled feed, and both are one word — what the camera can see — on the
heartbeat as `blind`, in the journal as `camera` rows, and on the panel where
the verdict goes.

**Stalled** is the camera handing over the same picture, byte for byte, as one
of the frames just before it. Not a still picture — the same one: a live
sensor's noise moves pixels on every frame however still the scene. Measured
with the suites' own sensor model (sigma 3 a pixel, drawn fresh per frame,
shrunk to the 640x480 preview the loop compares), in two cabins as dark as the
owner's — their box read 2 and 3 of 205 — and in the suites' lit empty one,
none of 59 consecutive pairs of frames matched in any of the three, and the
fewest pixels that differed between two frames was 102,285 of 307,200. The
suites' own fake cameras did the opposite — a still render, the same bytes
every capture — so they now flip the lowest bit of a different half of the
pixels on every capture, which moves the motion gate by 0.505 at most against
the 2.0 it calls still. A different half on *every* capture: two halves taken in
turn, which is what they first had, come round inside the frames the watch
looks back over — run that way, a working fake's still card was written as
stalled 7.3 to 7.6 seconds in, three runs of three.

Each frame is compared with the last **eight**, not the last one. The camera
cycles four buffers (`CAMERA_BUFFERS`, which `start_camera` asks for), so one
stuck handing that ring back would never repeat on the very next frame; and
twice four, because a read pairs its frame with the next capture, which never
comes past the watch — a buffer whose last turn was that partner was last seen
two turns back. Measured on the suites' fake camera handing back four buffers
in turn, at the real `STALL_SAY`, three runs each: with one frame kept or with
four, the verify beat's reads broke the run of repeats and no stall was said in
the 12.5 seconds of it; with eight, the row was written 6.8 to 7.1 seconds
after the freeze every time. A sparse sample of each frame is compared first
and the whole frame only when the sample matched, so on a working camera it
costs no more than the one whole compare it replaced — measured on the
development machine, two sets of nine runs of 4,000 frames: medians of 0.026
and 0.025ms a frame against eight, 0.027 and 0.028ms against one, compared
whole and copied. On a stall it is 0.127-0.134ms against 0.068-0.069ms, paid
only while there is nothing to read.

A frame with nothing in it that could show noise does not count: one flat
value all over, or black clamped against full well with nothing between — the
two places a sensor's noise is clipped away. Two of those match on a working
camera. One repeat of anything else is proof already; it is said after
`STALL_SAY`, which is `VERIFY_MAX`, because a camera frozen on an offer card
goes on re-reading that card and painting a live-looking verdict about it, and
`VERIFY_MAX` is how long this rig already lets a verdict outlive its card.

**That a working camera never repeats a frame is the model's claim, not the
IMX519's** — no frame off the real sensor exists here to measure. So the rig
measures it: every repeat is counted from start, the two-minute health line
says `N frames since start the same picture as one of the 8 before it — none,
if the sensor model the stall watch rests on holds for this camera` whenever
there are any, and every `seen` row carries the count as `repeats` — so it
reaches the copy machine from every shift that read, not only a log in the
car. On such a shift that number should be nought; anything else is this
camera saying the premise is wrong, long before six seconds of repeats in a
row could make a stall of it. (The line used to end "a live camera's never
are", the premise stated as the sensor's fact.)

**A stalled camera is not cured by waiting** — the owner's ran 9.4 days that way
— so once a heartbeat has told the panel, the scanner goes quiet exactly as a
stuck read does: no more beats, a `restart` row with the reason, and
`server.js`'s silence watchdog kills and restarts it after `SCANNER_SILENT_MS`,
counting it in `wedged` on `/api/status`. It also stops reading the frozen
picture the moment the stall is said. Frozen on a card, the verify beat went on
re-reading it with every verdict looking fresh, and the watchdog counts a
reading as the loop speaking — so without that the silence never came.

**...but at most once in ten minutes** (`STALL_AGAIN`). A camera a restart does
not cure stalls again in the first seconds of the run after it, and nothing but
`server.js`'s backoff — capped at a minute — limited the cycle: six seconds to
say it, thirty of silence, the backoff, the start-up, and round again all
night, three journal rows a time, with the panel flicking between the
autopilot starting and CAMERA STALLED. Were the never-repeats premise above
wrong for this sensor, the same loop would run on a working camera whenever the
scene sat still. So going quiet over a stall leaves a note for the run after
it, `.stalled` in the handoff directory (RAM where there is any, so a reboot
clears it), and a stall said while that note is younger than `STALL_AGAIN`
stays up instead — beating the stall to the panel, still reading nothing off
the frozen picture, comparing every frame so a camera that comes back is seen
on the frame it does — and goes quiet only once the note has aged out. The log
says so once, naming the cable.

**Dark** is the box the rig reads holding nothing the gain counts as a lit
screen for a minute (`PHONE_HOLD`), with no read going out in it. Asked only
where nothing tracks the corners — a box drawn by hand, which is the owner's
rig, or `--no-track` — because the tracker's `phone gone` row already answers it
everywhere else. "Lit" is AutoGain's own answer (`lit`: the box's brightness
against `exposure.LIT_ENOUGH`), the one the gain already refuses to brighten an
empty mount on, so the panel and the gain cannot disagree about the box.

**It does not say the phone is gone**, and it used to: NOTHING IN VIEW, "put the
phone in the mount with its screen on". Brightness cannot tell a missing phone
from a dim one — this repo has a lit screen on record reading 4 and a night-time
card reading 6, and the owner's reads either side of the blind week were 1-2 —
so a driver whose phone was in the mount and lit was told it was not, and the
remedy that would have worked went unsaid. **Nor that the rig cannot see a card
arrive**, which it said next: TOO DARK TO SEE, "no lit screen the rig can see
in its box". What the rig *can* say is that it cannot be sure of seeing one.
Under `LIT_ENOUGH` the gain does not rise on its own, and the motion gate —
what sends a read when a card lands — scores the card by how much the box
changed. Measured on the suites' Uber card mounted 1200px wide in a cabin
reading 2, as dark as the owner's, with the screen turned down and a fresh
draw of sensor noise for every frame — the gate's score for the card arriving
over the map, against the 6.0 it needs, by what AutoGain read off the box
before it came. Eight draws of the noise at each level near either line moved
a score by 0.02 at most; two scores under one reading are two brightnesses
that round to it:

| light mode, the box read | 7 | 11 | 18 | **23** | 28 | 46 | 53 | 56 |
|---|---|---|---|---|---|---|---|---|
| the card arriving scored | 0.62 | 1.28 | 2.23 | 2.48 | 2.88 | 5.39 | 5.72 | 6.03 |

| dark mode, the box read | 3 | 8 | 13 | 14 | 15 | 17 | 19 | **22** |
|---|---|---|---|---|---|---|---|---|
| the card arriving scored | 1.26 | 3.21 | 5.20, 5.52 | 5.72, 6.04 | 6.27 | 7.08 | 7.90 | 9.08 |

(In bold, the first reading over `LIT_ENOUGH`.) So under it a light-mode card
is not noticed at any reading measured, and a dark-mode one is from 14 or 15
up — by under five per cent at 15, about a third at 19. The reading cannot
tell the two modes apart: a lit dark-mode screen reading 15 to 19, and some
reading 14, is called dark although a card landing on it would be seen, and a
light one at the same reading would not be. Over the bar a light card is still
missed at 53 and noticed from 56, but there the screen counts as lit and the
gain climbs on it — up to twice a beat — or says *too dim* when it has nothing
left; under it the gain is held and nothing gets better. The reader is not the
limit: handed the dark-mode card reading 4, it read $16.05, 23 min and 8.4 mi.
Nothing sends it one. Hence **TOO DARK TO BE SURE**, "the rig may miss an
offer arriving in a box this dark", and a line asking for both remedies. It is
still not *too dim*: that is a screen the gain counted as lit and spent
everything on, this is one it never counted, and the same `lit` decides both —
`test_exposure` holds that from a gain already on its ceiling, the one place
*too dim* could fire on a dark box at all, and down to a box of pure black,
which used to keep the *too dim* of the beat before it.

A read going out clears it, since the rig was looking: most are the motion
gate's, and the one a card arriving sends is the first sign of it. Reads a timer
sends — the verify beat, a resample or dropoff window, a deferred trigger —
clear it too, which can only hold the word back. It can only see darkness — an
empty mount in daylight reads as lit — and a rig run with a fixed `--gain` has
no brightness beat and so no `dark`.

**On the panel** the word takes the verdict's place, in red: the label, a
dashed red border on the page's black, a ⚠ where PASS has its ✕, and the line
saying what to do. Red and still not PASS, which is solid-bordered on a red
fill under a cross. It takes the place with a reading on hand too, because a
frozen camera's readings look as fresh as real ones. The connection line says
*scanner running, cannot see* instead of *scanner reading*, and the dot beside
it goes red with it: the dot is the page's answer to whether anything is still
reading offers, and green beside those words was that question answered twice.
Measured at 800x480, 1024x600 and 480x320 in the phone layout: the word and the
line whole inside the card, and every control on the bar exactly where it was.

| the panel says | when | what to do |
|---|---|---|
| **CAMERA STALLED** | the same picture for `STALL_SAY` | nothing, at first: the rig restarts it itself — six seconds to say it, then the watchdog's thirty of silence, then however long the restart takes — at most once in ten minutes, which its line says, since a stall inside the ten minutes stays on the glass unrestarted. If it stays or keeps coming back, power down and reseat the camera's ribbon cable |
| **TOO DARK TO BE SURE** | nothing the gain counts as a lit screen in the box for a minute, on a rig with nothing tracking the corners | check the phone is in the mount with its screen on, and turn its brightness up; if it is there and bright, the box is drawn somewhere else — ▣ Set box |

A word the beat sends that the page was not taught reads **CANNOT SEE**. A
phase message — the autopilot speaking for a restarted process — clears it,
since the word belonged to the process before.

`doctor.py` reads the newest `camera` row of the newest run and fails *the
camera can see* while it says stalled or dark **and a scanner is running** to
stand by it, with how long — without blocking, since too dark to be sure can as
well be a phone in a pocket as a fault. The age is `scan_pi.age_ms`'s, the
scanner's own rule for a clock that may not be set; a preflight that cannot
import the scanner to ask it says so on that line, where it used to fail *the
journal file is whole* and skip *the journal can be written*. A run the
engine's power cut writes no stop, and its last word used to be read as now — a
camera stalled "for" every hour the Pi had been off, with a camera's remedy for
a scanner that would not start. With nothing running (read off `/proc`;
`UBERSCAN_PROC` stands in for it in the tests) the camera is not asked about:
the line is *whether the camera can see — not asked*, never a pass mark beside
*the camera can see*, and says what a run that ended with no stop last said,
with no age. `📷 Snap`'s reader.json carries `blind` with the rest of the last
beat.

### A page nothing linked to, five buttons one press from dead, and a backup with a hole in it

**The map page did not exist.** Not in the sense of being unwritten — it works,
it has its own suite, and every check in that suite was passing. Nothing linked
to it. No page pointed at `map.html` and `map.html` pointed nowhere back, so the
only way in was to type the address and the only way out was the back button. A
working feature nobody can reach is not a feature, and a suite that proves it
works without asking whether anyone can get to it is the shape this project
keeps finding. The offer log now carries `⌖ Map` and the map carries a way back,
and the map suite asks for both — it was the file already holding "the server
serves the map page", one question short of the useful one.

The offer log is the right door rather than the driving screen: the map sends
place names to a public geocoder at one request a second, which is a thing to do
parked on a monitor, not at a red light.

**Five controls, one press from dead for the rest of the shift.** `fetch` has no
timeout of its own. A socket the far end accepts and never answers on — which is
exactly what a car hotspot the Pi is associated with but cannot reach through
produces — leaves the promise pending for ever, and nothing after it runs. Every
control on the driving screen's bar cleared its busy flag in the `.then()` after
the fetch. So Took, Drop, ⌖ Dropoff, ⟳ Re-find (since removed) and "✓ Read this box" each sat at
"…", disabled, from one press until the page was reloaded, with nothing saying
why.

`loadShift` already knew this and guarded itself, in a comment explaining the
exact failure. That guard is now `ask()` and all six go through it: a deadline
makes the promise settle, `AbortError` lands in the `.catch` each control already
has, and the "not saved" state a driver can act on is what appears. Seven
mutants, seven caught — the last after the check for ⌖ Dropoff was rewritten,
because it asked about `disabled` and that button says its busy state in its
label, so it passed over a control stuck at "⌖ reading…" for the shift.

Driving it needed Playwright's fake clock. Twenty seconds of real waiting, plus
the thirteen ⌖ Dropoff takes on top, put the browser driver past the watchdog
that stops a hung section eating the whole run — the timers are the real ones at
their real settings, and only the waiting is skipped.

**The offers read before the rig knew what time it was were never backed up.**
The Pi has no clock: it boots in 1970 and jumps when the network arrives, and a
card read in between is on disk stamped with a moment that never happened. Every
ordinary sync sends from an hour before the copy's newest row — a number in the
trillions — so a 1970 stamp is below the floor and was stepped over. Only a
hand-run `--all` ever carried one.

The reconciliation could not catch it either: both ends count inside the same
window, a row with no date is in no window on either side, so the counts agreed
and nothing looked missing. Meanwhile the offers page tells the driver those rows
are "still in the journal file on disk" — true, and on exactly one disk, the SD
card in the car, which is the thing the backup exists for. They go on every tick
now; there are never many, and the far end stores an (id, seq) pair once however
often it arrives.

**The target advice quoted a different line from the one it recommended.** The
page prints one sentence: *"taking the first one at or above $12 whenever free
gives 173 trips."* At $12 it gives 187. `suggested` is the bottom of the plateau
and `trips`, `takes` and `hours` were read off the argmax, which is a different
line — this file had already caught the same mistake twice, for the stability
check and for the gain, written the reasoning out both times, and not applied it
to the counts.

The interesting part is why it survived. Usually those two lines are the same
number: the replay curve climbs to its peak and the 95% band spreads upward from
there, so the bottom of the plateau IS the argmax. A sweep of 3,897 shapes that
produced an answer separated them in none. The check needed a two-population
market — a bulk of cheap offers around $10/hr against a dense cluster from $38 to
$52 — to put a shallow shoulder under the peak and pull the plateau's bottom down
to $12. The check says out loud that the two lines are far enough apart on that
fixture to tell, because on any other recording it could not fail.

That hunt also corrected a measurement of my own. A first attempt reported the
page saying 108 trips where the line gives 314, which was not a fault at all —
the comparison had been made against a different row set, not a different line.

### One limit written in two units, and the screen that hid the clock

**The backup had a size it could not check.** `sync.py` chunked its uploads at
2000 **rows**; `server.js` refuses a body over 8MB of **bytes**. Nothing held the
two together — the tie was a sentence, "a row is a few hundred bytes", and a row
is not a fixed size. It grows every time a field is added to what is worth
keeping, and `places`, `text`, `untimedMiles` and `mergedFrom` all arrived after
that 2000 was chosen. (Measured today: a row carrying two addresses and its OCR
text is 1062 bytes, so 2000 of them is 2MB. The margin was real. It was also
invisible from either constant.)

What made that worth fixing rather than documenting is how it fails. Measured: a
9MB upload came back to the sender as `ConnectionResetError`, because the far end
called `req.destroy()` before writing its 400 and Node resets a connection whose
response ends with the request still arriving. `sync.py` cannot tell a reset from
being out of range — and being out of range is *normal in a car*, so it says
"will try again next time" and exits 0. The only backup of the only irreplaceable
thing on the rig would have stopped working, permanently, while every tick
reported success. Its own comment claimed a body over the cap arrives as an
`HTTPError` worth a non-zero exit; that branch was unreachable.

Both ends. `readBody` now drops the buffer and drains the rest instead of
destroying the socket, so the refusal is readable — and that is a near-miss cure,
not a guarantee, which the comment there now says: past roughly twice the cap
Node stops feeding the request and the sender's remaining write still breaks
(measured: 9MB readable, 16MB a broken pipe). No server can make a client read an
answer it is not looking at yet. So the guarantee lives on the sender, which now
measures chunks in the same unit as the cap they have to fit inside, at half of
it — the far end counts characters and this counts bytes, and bytes are never
fewer. A row too big for a chunk of its own is still sent rather than skipped:
dropping it would lose a row in silence, which is the failure the whole limit
exists to prevent, one row further along. Six mutants, six caught.

**`Scanner.feed()` was a second way in, and the wrong one.** Gate the frame, then
read it — and nothing called it. The loop in `scan_pi.py` does those two steps
itself because between them it re-finds the phone's corners, converts them to
sensor coordinates and decides whether this is the card it was already watching.
Worse than redundant: `feed` called `should_read(frame)` with no scale, and the
scale is what confines the motion gate to the phone. Without it the gate measures
the whole picture and fires on a hand moving past the windscreen. Anyone who
found it and used it would have got a scanner that read on the wrong frames, from
a method whose name says it is the normal way in. Deleted, with a check that it
stays deleted.

**The 3.5" hat had the clock hidden.** `#detail` is not only diagnostics. It is
how old the reading is — the one figure on the driving screen that is acted on
continuously, because it is what says whether the numbers belong to the card in
front of you or the one before it — and, when there is no card, the whole of what
the page has to say: *"nothing from the scanner for 40s — it may have stopped"*,
and the instruction for aiming the mount. The hat's stylesheet reclaimed the line
with `#detail { display: none; }`. So the smallest screen, the one with the least
room to work anything out, was the only one that could not tell a stopped scanner
from a quiet one and had no instructions for pointing the camera. The diagnostics
now have an element of their own — they were bare text nodes, which CSS cannot
address, and that is *why* the whole block had to go — and the line stays.

Putting it back needed 10px the panel did not have, and looking for them found
something worse. **The verdict was already sliding off its own card.** `#verdict`
is a centred flex column, so content taller than it spills equally out of *both*
ends, and the top of the card is where the word ACCEPT and the rate live. On a
card carrying three notices at once — a distance that could not be read, an hour
worked out without one, a journey still arriving — the hat put the headline 2px
above the glass and the word PASS 25px above it, clipped away by `#app`. On the
800x480 panel the rig is actually bolted to, a long enough notice did the same.
Every existing check passed: the text was in the DOM, and nothing had asked where
it landed.

One declaration fixes it, and not the obvious one. A flex item's automatic
minimum size is its own content, so the block of prose refused to give even
though it was the only item with anything to give — and the rule that removes
that floor is `overflow` being anything but `visible`. `overflow-y: auto` makes
the notice shrinkable and what does not fit reachable, in the same word. A
`min-height: 0` beside it is what everyone reaches for and changes nothing; the
mutation run is what said so.

Two more on the hat: the four card figures went from a value stacked over its
label to a value beside it — 41px rather than 78, nothing dropped and nothing
smaller — and the headline gives up as much again as it already gives a pair,
only when there is a pair, so the stack line stops hanging outside the card it
belongs to. Eight mutants, eight caught, after three survivors sent three of
these back: `min-height: 0` did nothing, a `scrollHeight` comparison answered yes
for the version that scrolls *and* the version that paints the words off the
screen, and smaller notice type on the hat bought a fraction of a line and a
claim nothing could check. That one is not in the file. **What the checks say
now** is that a notice is whole or scrollable but never cut, that the three-note
card reads whole on a panel with the room and by scrolling on the one without,
and that nothing in the card hangs outside it — asked against the card's box and
not the window, because overflow eats the padding first and a verdict label
painted across its own border passes every question about the glass.

### Six places the record disagreed with the screen

Every one of these is the same shape: a number the driver saw, written down or
locked in or carried forward as a *different* number. None of them threw.

**The log row was re-deriving what the panel had already decided.**
`journal-client.js` built its row out of `parsed`, not out of the verdict. On a
delivery card that is two different offers. The card states "24 mi" with no time
beside it, `rate()` recovers the lost decimal to 2.4 and works the hour out over
that, and the row went to disk saying 24 — beside a `$/hr` computed over 2.4.
A row that cannot be reconciled with itself is worse than a missing row, because
it argues. Minutes had the same split: a delivery card's minutes are the time
left until the deadline, which `parse()` cannot know and `rate()` does. The row
now takes `cardMinutes`, `miles`, `fromDeadline`, `milesCorrected` and
`milesUncertain` off the verdict, and only falls back to the card's own figures
for a reading that predates them. Four mutants, four caught.

**The lock could not see two-thirds of the card.** `scan.js` decided a reading
had settled by comparing `pay|minutes|miles` against the last one. A DoorDash
card carries a deadline and an item count and — the case that made this real —
*the same three numbers two hours apart*, one worth `$58.97/hr` and one worth
`$7.69/hr`, because the hours left until the deadline had run down. The
signature saw no change and locked the stale verdict. It is now
`pay|minutes|miles|deliverBy|items`. Holding this took splitting the fixture so
that the deadline and the item count each differ alone; with both moving at
once, either half of the fix looked sufficient. Four mutants, four caught.

**"No distance on the card" was printed as a rate, not as a ceiling.** When
`uncosted` was set, the note explained the *distance*, and the big number above
it stood unqualified. The hour worked out without a distance is an upper bound —
every mile that is really there only makes it worse — so the note now says so in
the sentence that is actually about the number: *"No distance on the card — rate
is a ceiling"*, and *"Distance unreadable — rate is a ceiling"* when a distance
was there and could not be read. Two mutants, two caught.

**Hiding a card and un-hiding it left the outcome to file order.** A `rule` row
says *hide every card matching these three numbers*; un-hiding writes another
with `hidden: false`. The fold took whichever it met last in the file, which is
insertion order and not time order — and rows arrive out of order routinely,
because the sync appends a chunk from the rig into a copy that has been written
to at home. The fold is now by `rule.at`, newest wins, with `>=` so that two
rules sharing a millisecond still resolve to the later one in the file. Two
mutants, two caught.

**A recalibration from a saved image threw the focus away.** `calibrate.py
--from-image` has no camera, so it has no lens position to measure, and it wrote
`null` — over a `lensPosition: 4.62` that a real run had measured against the
real mount. The scanner then fell back to a hardcoded `4.0` and every card after
that was read slightly soft. It now keeps what was on disk when it cannot
measure, and still takes an explicit `--lens`. Proving that needed a check that
`--lens 3.1` *wins*, or "always keep the old one" passes too. Two mutants, two
caught.

**The Set box button stayed live while the box was being drawn.** Switching the
view out from under an in-progress drag left the drawing bound to a frame that
was no longer on screen. The button is now disabled for the duration, with a
title saying why.

### Four checks that could not fail, one of them written that morning

The audit's twelfth agent was pointed at the suites rather than the code, on
this project's own rule that a check which cannot fail is worse than no check.
It found four, and the first is the worst kind: a check written to verify a fix
made the same day, reported as verification, that had never run.

**`test_stacking.py`** compared the recorded pair verdict against the live panel
with `get('/api/status').get('stack')`. `/api/status` has no top-level `stack` —
the panel's is at `last.stack` — so the value was always `{}` and the `if _live:`
around it meant the comparison had never once executed. There is no `if` now: an
empty answer is a failure, because that endpoint is supposed to be showing a
pair. Proved by forcing the panel's own verdict to 'go' and watching the suite
fail, which it previously would not have.

**`test_scan_pi.py`** guarded two resample checks with `if span > 2.0`. Measured
across runs, the span is about 0.4s — a nine-second drive, but the reads bunch at
the start — so those two checks had never executed either, and the suite's count
was two short with nothing saying so. The span is a property of the harness, so
it is asserted rather than tiptoed around; the count went from 263 to 266.

**`test_pipeline.py`** had `eq('it is a function of the geometry and nothing
else', centred_roi(0.64), centred_roi(0.64))` — a pure function called twice in a
row and compared with itself, which is as true of a function that accumulates as
of one that does not. Mutating `centred_roi` to widen with the history of shares
it had seen left it passing. Other calls go in between now, and that mutation is
caught.

**`tests/advice.test.js`** had `if (a.ready) { ok_('a market this clear gets an
answer', a.ready); … }` — true by construction inside the branch — with an else
arm that accepted a refusal, so five checks could go quiet and the count would
just drop. And a second `else { ok_(…, true) }`, which is the shape stated
outright. The answerable market now asserts an answer; the refusal arm names
which refusal.

### A loss that read as a gain, next to the same figure written correctly

live.html states the rule at line 615: *"-$10.60", not "$-10.6". A minus sign
wedged between the dollar and the digits is a dash at a glance.* `rateText`,
`money` and the `earned` figure all honour it. The working line under the
headline had **its own copy** of the formatter and did not, and so did the shift
line's median — so a card worth -$13.24/hr printed

    -$13.2     the headline
    $-13.2     the working line, immediately below it

Reachable on an ordinary card at the IRS rate the README itself recommends:
$2.50 over 12.4 miles at $0.70/mile. The duplicate is deleted — the working line
calls `rateText` — and the median is signed the way the `earned` figure three
lines above it already was. The check is made against every rendered text node
on the page rather than one element, so a `$-` written anywhere is caught; it
walks text nodes and skips `<script>`, because the page's own source contains
the string `"$-10.6"` inside the comment explaining why it must never render one.

### ...and the other half of the pairing fix

Teaching `recordPairing` to use the driver's real target fixed what gets written
from now on. Every pair row already on disk still says `go`, and the offers page
was still reporting those as *"the panel said: take it"* — in the tally, in the
per-row "Called it" line, and in the colour of each dot.

`judged` is the row saying whether its verdict is the one the driver was shown.
It is absent on every older row, and absent is not "fine" — it is the unknown,
and this page may not report an unknown as a word the panel used. Those rows now
read **not recorded**, with a sentence saying why and their own figures left
alone, and they are counted in their own bucket rather than as a verdict: how
many of the record cannot be graded is the measurement, and folding them into
"no answer" would have hidden it just as reporting them as "take it" did.

### A brute force run against the wrong flags

Last week's `untimed_miles` deleted its own guard for a token that will not
become a number, on the strength of a brute force over every token `DC` can
produce — 10,709,310 of them, none of which failed. The brute force was run
against `DC` **case-sensitively**. `LEG_ORPHAN` is compiled `IGNORECASE`:

    DC case-sensitive: 0123456789BIOQSZbilosz
    DC IGNORECASE    : 0123456789BILOQSZbiloqsz

`L` and `q` are in the class and `DIGIT_FIX` has no entry for either, so
`(3.q mi)` is a bracket the pattern really produces and `to_number` answers
None for it. With a second orphan already holding a number the comparison was
`None > 9.0` — a **TypeError out of parse()**, on the Pi, where the browser port
returned 9. A read that raises is a card the rig does not read.

The lesson is narrower than "always guard": a claim about what a regex can
produce has to be made against the flags it is compiled with.

Restoring the skip is half of it. The other half is that an orphan which will
not coerce still means a leg went untimed — the size is simply unknown, and
unknown is not small. `most_of_the_journey_missing` refuses on `shortATime`
when there is no number, the same way it refuses a reading with no distance at
all. Returning None and letting the rule read it as "nothing missing" would
have dropped the refusal exactly where the reading is worst.

### Two ends the window kept and then threw away

`_merged` rebuilds `places` from the whole window because "an address is exactly
the field a single frame loses" — and then `pickup` and `dropoff` were still
whatever `dict(parsed)` copied off the frame that lost it. A card whose map was
read three times and lost on the fourth merged like this:

    places  : ['Jamboreeton Blvd, Ivyhame', 'N Vosk Pkwy NW, Ivyhame']
    pickup  : None
    dropoff : None

Those two fields are what the journal row stores, what `map.html` pins, and what
the stacking advice asks `sameArea()` about. The window's whole reason for
keeping the addresses stopped one field short of everything that uses them. Both
are re-derived from the merged places now, through the parser's own rules —
including the refusal for a card that prints "Customer dropoff" and no address,
which is the fault `find_dropoff` was corrected for in the first place.

### The cap that deleted what it moved aside

`_roll_if_huge` moved the live journal onto `<journal>.1` with `os.replace`,
which overwrites. So the **second** roll deleted the first archive — no
exception, no complaint, nothing on disk to say it had happened. On the same
mechanism at a small cap: **39 rows written, 9 still findable afterwards.**

That is the failure mode of the very thing the cap is for. `MAX_BYTES` says it
exists so a bug writing on every frame instead of every offer cannot quietly
fill the card, and in exactly that case this rolled again and again and shredded
everything behind it. The chain is shifted now — `.1` becomes `.2`, `.2` becomes
`.3` — so nothing is destroyed and `.1` stays the newest, which is what
server.js stats to notice a roll at all. A second roll also says so out loud,
and says what it adds up to: at 5.7MB a week (`journal.WEEK_BYTES`) each roll is
at most about twelve weeks of driving, so a rig on the road all year rolls at
least four times. The line used to call a second roll a bug rather than a
season, against a yearly figure nobody had measured; it now prints the most
weeks the rolls can amount to. That is a ceiling, because the week is a floor
on the rate — a real rig writes `seen`, `screen`, `promo`, `pair`, `mark` and
`up` rows the replay did not — so a card rolling sooner is ordinary; rolls days apart
are the bug.

### A recovery that had never once fired

`track.py` has a rule for the state the rest of the tracker cannot get out of:
*"a screen that holds the centre, while the corners do not, is not a candidate
to be weighed against a stored size — it is the phone."* It is guarded by
`self.agreeing >= self.centre_agree`, and the size gate twelve lines below sets
`agreeing = 0` on every refusal.

The centre rule exists **for** candidates the size gate refuses. It was gated on
a counter that its own precondition had just cleared, so it could never reach
two. Measured over 40 checks of a phone re-seated to 0.72x sitting on the frame
centre, with the corners parked aside: `centred` stayed 0.

The rig did get out of that state — by the 30-second re-baseline, which fired
and moved the corners. So this was a redundancy as well as a dead branch, and
what it was worth was speed: half a minute of reading through corners that are
on the wrong thing is most of an offer's life. It has its own counter now and
adopts on the third check. Its guards were never exercised in that whole time,
so they are pinned too: a wide bright thing is not the phone, nor a tall narrow
one, nor a phone the corners are already on, nor an empty mount.

### Two copies of the crop, and a multiplier that was never checked

`crop_box` and `read_height` existed byte for byte on both `Geometry` and
`Scanner`, and both copies were live: Geometry's are what `_look` reads,
Scanner's are what scan_pi reads for the health line and for the crop outline on
the live view. Two answers to one question drift, and these two decide which
pixels tesseract is handed. Scanner's delegate to Geometry now.

And the module docstring's headline argument — *"four times the pixels measured
26% more time, so the wins are in not running it, not in shaving pixels"* — has
the arithmetic wrong. 1.83MP against 0.76MP is **2.4** times the pixels, not
four. The 26% was measured; the multiplier attached to it was not.

### One bad byte, and the whole journal read as empty

A twelve-agent read of the tree, each agent held to this file's own standards
and made to prove its findings by running them. The two worst are both about
the same thing: a figure or a record that is confidently wrong.

**`rpi/journal.py` opened the journal as text.** The decode then happens for the
whole file at once, so a single corrupt byte anywhere in it raises
`UnicodeDecodeError` out of the iteration, the catch-all at the bottom throws
away every row already parsed, and `rows()` hands back `[]`. Measured on a
five-row file with one byte flipped:

| reader | rows | torn |
|---|---|---|
| `server.js` | **4** | **1** |
| `rpi/journal.py` | **0** | **0** |

Four lines were still perfect JSON and Python returned none of them — and
reported the file as whole, because the torn counter added the week before
never ran either. One failing card sector cost the entire journal, silently.
Read as bytes now, decoded a line at a time, so a bad byte costs its own line
and no other. Two readers of one file disagreeing about what is in it is the
fault this project keeps finding; this was the side that was wrong.

**And `[]` meant two different things.** A file that cannot be opened at all is
not a file with nothing in it, and every caller read it as the second. `sync.py`
took the empty list as "nothing new", exited 0, and **stamped the copy fresh on
the way out** — which `doctor.py` then reported as a healthy backup made minutes
ago, next to its own journal check finding zero rows and zero torn and passing.
A rig saying everything was fine while nothing at all was being copied off it,
which is the one direction this backup must never fail in. `rows()` now sets
`unreadable`; the sync refuses to stamp and exits non-zero; the preflight fails
and says it is not an empty journal.

### Every pairing said the panel had advised taking it

`recordPairing` took the driver's money off the wrong object:

```js
Advice.stack(held, offer, { target: offer.target, band: offer.band,
                            costPerMile: offer.costPerMile }, now)
```

`offer` is what `scan_pi.emit_offer()` prints, and it has never carried those
three: they are the driver's settings, not properties of a card, and they ride
the *reading* beside it. So `Advice.stack` got three undefineds, which default
to zero — a target of $0/hr that every rate on earth clears. Measured on a real
pair, $12.45 over 30 minutes in the car against a $3.00 over 40 card at a $25
target:

    what the PANEL showed : {"state":"no",  ...}
    what the ROW recorded : {"state":"go",  ...}

The range and the geography in the row were right. The one field the row exists
for was a constant. The comment above that function says the file is there to
answer *"when it said take both, was it right?"* — and a notebook in which it
always said take both cannot be graded, only believed.

**The suite passed throughout, and its own fixture is why.** `test_stacking.py`
supplied `target`, `band` and `costPerMile` on the offer it fed in — fields the
real scanner does not send — so the code under test was handed the very thing
whose absence was the defect. That file carries a long comment at the top about
this exact trap, written when it happened before. It had grown back on the
pairing path. The fixture no longer invents them, and the check is now on the
verdict's **value**, held against what `/api/status` is showing at the same
moment, rather than on the key being present.

### A token the installer had just proved works, dropped by systemd

`tools/install-sync.sh` wrote `Environment=SYNC_TOKEN=$SYNC_TOKEN` unquoted.
`rpi/install-service.sh` next door carries nine lines about exactly this hazard
over `SCANNER_ARGS`; the sibling had none. Asked of systemd itself:

    token 'a b'    -> Invalid environment assignment, ignoring: b
    token 'pc%25'  -> Failed to resolve specifiers in SYNC_TOKEN=..., ignoring

A passphrase with a space in it — which the installer has *just tested by using
it to reach the copy* — is truncated into a log nobody reads. The far end then
answers 403 to every run and the backup stops, with an installed timer and a
success message on screen.

Quoted now, and the `%` doubled, since systemd expands specifiers inside
`Environment=` even within quotes. The quoting could not simply be written into
the heredoc: bash performs quote removal *inside* `${SYNC_TOKEN:+...}`, so the
quotes were gone before the line reached the file — measured, not guessed. The
line is built in a variable first. That installer had no test at all; it has one
now, and it asks systemd rather than a regex.

### A hole in the one file that cannot be rebuilt

Three readers of `journal.jsonl` had the same line in them:

```js
} catch (e) { /* a line torn by a power cut; skip it */ }
```

```python
except ValueError:
    continue        # a torn line; skip it and carry on
```

Skipping is right. The file is append-only, it cannot be repaired, and one bad
line must not cost the other fifty thousand. Saying **nothing** was not.

This is the one artefact the rig produces that cannot be regenerated. A row that
will not parse is an offer that is gone — nothing keeps a second copy of a line,
and the machine at home faithfully receives the hole. It vanished out of every
figure on every page with nothing anywhere saying so, which is the failure this
file keeps writing sections about, on the file that can least afford it.

The write side had already thought about this. `append` starts a fresh line when
the last one never finished, so a stub left by a power cut costs one row and
does not fuse to the next — its comment says *one torn row is the cost of a power
cut; two is a missing byte*. The read side was the half that never reported the
one.

**One is not the case worth alarming about.** The card loses power when the
engine does. The case worth alarming about is a number that grows, because that
is an SD card beginning to go, and the entire value of noticing is noticing while
there is still something to copy off it. So: `/api/journal` counts them beside
`beforeClock`, the offers page names them in the same list and says plainly that
those offers cannot be recovered, and the preflight passes at one and fails at
more — *copy the journal off it now, then check the card*.

**The line being written right now is not a casualty.** The scanner appends
while everything else reads, so the last line of a live journal routinely has no
newline on it yet. Counting it would report a fault on every busy shift. Only
lines that are terminated and still will not parse are counted — and a real
stub becomes terminated on the next append, so nothing is missed by waiting.

Ten mutations, ten caught, including the two that matter most for a count kept
across an incremental read: one that reset it on every parse of the part that
grew, and one that counted the row in flight.

### The row that said it was refused and would not say why

`journal.py` was working the verdict out a second time:

```python
why = OP.doubt(pay, minutes, miles)      # three numbers
```

`rate()` already decided that, and it decides it on more: `OP.doubt` takes three
figures and can only ask whether those three can be true, while `rate()` also
weighs the shape of the reading and refuses a rate worked out over one leg of a
journey the card printed two of. So the moment the refusal above existed, the
two answers came apart — a card the panel refused at $220.80/hr was written down
as `state: 'doubt'` with `doubt: None`. **A row saying it was not judged and
declining to say why**, which is the one thing a record of a refusal is for. The
CSV column had been exporting a blank reason for it.

The offers page then explained it with the first branch that matched: *the
scanner never saw the whole card — only part of the journey was in the crop*.
The card was fully in the crop. Its second leg was in the picture and its hour
read as an `l`. A wrong explanation is worse than a vague one, because it is
read while deciding whether the rig made the mistake or the driver did.

The row takes the verdict from `rate()` now, the way `miles` and `minutes`
already do and for the reason already written above them — two answers to one
question drift. It keeps `untimedMiles` too, since `leg` alone cannot tell a
missing walk to the door from a missing trip, and that is the difference between
a reading that was nearly right and one out by a factor of eight. The page has
its own sentence for it, ahead of the crop one, and the flag no longer calls it
*outside the range a real offer falls in* — nothing about it is.

The medians were never affected: `whole === false` is true of every such row and
`trustworthy()` excludes it. That held by argument rather than by construction,
so the row now marks itself `suspect` as well — `whole` is an *argument* to
`row_for`, and a caller that got it wrong would have put a $213/hr reading into
the figures.

Seven mutations, seven caught, after two rounds. The first round had two
survivors and both were the check's fault rather than the code's: the fallback
for a hand-built rate dict was being proved with a card where *nothing was
wrong*, so both branches answered `None` and dropping the fallback looked like a
working change. And a second `if why == 'leg'` guard turned out to be reachable
by no input at all — `rate()` already sets the field only for that verdict — so
it was deleted rather than propped up with a contrived fixture.

### 104 offers, 2076 lines, and no check on the export

The CSV is the one thing this project produces that leaves the machine and is
opened by something else. Every page here is driven through a real browser. The
export was tested by being looked at.

`text` is the reader's own output, line breaks and all, because the line breaks
are the part a later question is most likely to need. Put in a cell raw and
quoted, that is **legal** CSV — a quoted field may contain newlines, every
proper reader handles it, and all 104 records in the driver's own export have
their 37 cells.

It is also 2076 physical lines for 104 offers, **103 of the 104 spanning more
than one**. `wc -l` says 2075 offers. So does `head`, so does `grep`, so does
any five-line script or importer that splits on newlines — and not one of them
says it is guessing. The fix is the one already used two lines above it in the
same function, where `scans` is JSON-encoded to dodge the neighbouring version
of this problem: the text round-trips exactly and one record is one line.

The suite it never had now holds the export to the properties a spreadsheet
fails silently on — every record carrying the header's cells, an address with a
comma in it surviving as one cell, a quote the reader invented not ending the
field early, booleans as something summable, an absent field empty rather than
the word `None` — and to the round trip, so the column keeps being able to
answer the question it is in the file for. Five mutations, five caught.

### Four faults in a page built to find faults

`map.html` exists to let a person check what the rig read, because the rig
cannot. Driven through a real browser against a stubbed geocoder, it had four
faults of its own, and the first one is the one that would have cost someone
else something.

**The rate limit applied to nothing at all.** Nominatim asks for at most one
request a second and blocks the projects that do not keep to it — and being
blocked is not one bad run, it is this page not working for anyone who pulls
this repo. The wait was written, and then asked for at the wrong moment:

```js
var hit = await lookup(q);                 // lookup() caches its own answer
...
if (!cached(q)) await sleep(1100);         // ...so this is never true
```

`lookup()` writes the answer into the cache before it returns, so the test made
after it always found the key and always skipped the wait. Every lookup that
used the network was exempt from the limit; only the ones that *failed* were
slowed down, since a failure is not cached. Measured against the suite's stub:
**six questions in 33 milliseconds**, under a rule of one a second. The fix is
to ask before the call, not after — and the deeper fix is that the query string
was being built by hand in three places and only one of the three was consulted
at the right time. It is built in one now. The suite records the gap between
every pair of questions and holds the smallest to a second: 1105ms measured,
3ms on the reverted code.

**One bad lookup hid the whole shift.** A geocoder handed a misread street
answers anyway, with a real place somewhere and the same confidence as the right
one. That is *exactly* what this page is for — a person spots a pin in Idaho
instantly, where the rig never could. But `fitBounds` over a set containing that
pin is a map of the United States with the shift as a single dot, so the one bad
lookup hides the ninety good ones the driver came to check. Pins further than 75
miles from the **median** of the rest — the median, because the mean is dragged
by the very outlier being looked for — are now drawn in red, listed with how far
out they are, and given no say in where the map looks. 75 miles refuses nothing
real: a long ride is forty.

Listing them and keeping them off-screen is a contradiction, so each listed
stray takes the map to it when tapped. A stray that cannot be reached is a claim
the driver cannot check, which is the thing this page is against.

**A hundred offers at a dozen shops looked like a dozen jobs.** Every job at the
same merchant geocodes to the same coordinate, and the page was stacking one
marker per *offer* on the same pixel: popups unreachable under each other, and
how often a place actually came up — most of what makes a map of a shift worth
looking at — invisible. One pin per distinct place now, with the number of jobs
drawn on it, keyed on the place **as the card wrote it** rather than on the
coordinate: two spellings that happen to resolve to the same point are two
things the rig read, and what the rig read is the subject.

**And the sidebar lists stopped at twenty-five in silence.** The whole argument
for that sidebar is that a map showing the fifth it managed reports the rig as
doing better than it is. A list showing the first twenty-five of twenty-eight
failures makes the identical mistake one level down. Each list says how many it
did not show.

Nine mutations, nine caught. The suite gained a pin in Idaho, a place shared by
three offers, and twenty-six addresses nobody can find — the last two past the
cap, deliberately, and dated newest so the journal's own ordering does not push
the one named failure out past it and let a check pass by not running.

### $220.80 an hour, on a card where every figure was right

    UberX $18.40  5 min (2.1 mi) away  l hr 24 min (7.8 mi) trip

The trip leg's hour is an `l`, so that leg has no readable duration and
`find_legs` refuses it — correctly. The leg is then dropped whole, taking its
7.8 miles with it, and the journey the rate is worked out over becomes **the
drive to the rider**: $18.40 over five minutes. **$220.80/hr, green ACCEPT,
against a true $12.40 PASS.**

Nothing on the panel hedged it, and no check on the figures could. `$18.40` is
an ordinary payout, `5 min` an ordinary leg, and the pair clears `SANE_RATE` at
the ten-minute floor by a comfortable margin — `doubt()` passed it, and was
right to. `is_whole` was already false, so the rig went on resampling, but a
card whose hour never reads properly stands there in green for the whole life of
the offer.

**What was wrong was not a number.** It was that most of the journey was not in
the reading at all — and the card says so, in the distance printed beside the
minutes that did not read. `shortATime` has been detecting exactly that since
the orphan-bracket rule was written; it was spent on `is_whole` and on nothing
else, and `is_whole` only slows the rig down. It never reached the money.

**Which leg went missing decides how bad it is**, and that is the reason this is
not simply `shortATime`. Two cards from the corpus, one character apart:

| card | reading | true |
|---|---|---|
| `$16.05 ٣ min (1.1 mi) away 20 min (7.3 mi) trip` | $48/hr | $42/hr |
| `$16.05 3 min (1.1 mi) away ٢٠ min (7.3 mi) trip` | **$321/hr** | $42/hr |

The first lost the approach, which costs the journey the two minutes it takes to
reach the rider — a hedge, not a refusal, and refusing it would cost the driver
a usable answer on a card the rig very nearly read. The second lost the trip,
which costs it the job.

`untimed_miles` reads the orphan brackets as numbers rather than counting them,
and the rule is a comparison: **when the leg that could not be timed is bigger
than the journey the reading holds, no rate is shown.** 1.1 against 7.3 is a
hedge; 7.3 against 1.1 is a refusal. No label is needed for it, which matters on
cards where the labels did not read either. A reading holding no distance at all
is the same case: knowing nothing about how far a job goes is not a reason to
trust its minutes.

It joins `doubt` — `'leg'` — so the machinery is the one already there: the
verdict is withheld, every figure stays on screen because the driver is holding
the same card, and the row still reaches the journal, because a reading this
project got wrong is the most useful row in the file. The panel says CHECK THE
TIME with the reason under it in words, including how much of the trip is
missing. A frame that reads the leg clears it.

Of 266 corpus cards, eleven carry an orphan distance and **three** change
verdict — every one of them the catastrophic kind. The stacked card whose
`(4.0 mi)` belongs to no leg keeps its PASS; the approach-leg case above keeps
its ACCEPT.

Sixteen mutations, sixteen caught, across both ports and the panel. Two of them
found real gaps rather than confirming the fix: no corpus card exercised a
reading with no distance at all, and none had two untimed legs to prove the
larger is the one that counts. A seventeenth — an orphan whose digits will not
coerce — could not be caught, and brute force over all **10,709,310** tokens
`LEG_ORPHAN` can produce says why: not one of them fails to become a number.
The guard was deleted rather than kept as a line no check can fail on.

### The focus the shift was pinned at, and the frame it came from

Calibration keeps the sharpest of six frames, because the frame it writes the
corners from is the frame every read of the shift is cropped against. It then
measures the exposure on that screen — eight rungs, three frames each — and only
after that writes the file, including:

    'lensPosition': source.lens_position,

`source.lens_position` is not a property of the calibration. `preview.py`
rewrites it from the metadata of **every frame it pulls**, so by the time this
line runs it holds the focus the lens had drifted to at the end of two dozen
frames taken at forced exposures, with the lens free to hunt the whole way.
Measured on a fixture stepping the lens 0.02 a frame: the kept frame was taken
at **4.06** and the file was written with **4.60**, thirty frames later. The
scanner pins that number for the entire shift.

It is the quiet kind of wrong. `config.json` looks right. `config-preview.png`
looks right, because the preview is rendered from the kept frame. Nothing says
anything. The only symptom is that every read of the night is a little softer
than it should be — and a softer read is a misread leg, or a lock that never
happens, which is an offer that never reaches the journal at all.

The lens now travels with the frame: `_frame_to_keep` reads it in the same
breath as `source.frame()` and returns it alongside the frame and the quad, and
`calibrate_from` writes the one that came back. Three mutations, three caught —
the old line restored, the lens taken from the last frame of the run rather than
the kept one, and the read moved one frame early.

### A notice that told the driver to dim a phone in their pocket

`too_bright` puts a red line on the driving screen: *the phone is brighter than
the camera can take — turn the screen brightness down a notch.* It is set from
`_split` saying the camera is out of room — gain on its floor, no shorter rung
to fall to.

An empty mount in direct sun is out of room in exactly the same way. `too_dim`
has been guarded against that case since an empty cradle was first told apart
from a dim card, on the grounds that *the driver would turn up a phone that is
in their pocket*; the identical guard was simply missing from this end. Driven
on the exposure harness with the tracker reporting no screen, forty beats of
sunlit empty cradle raised the complaint every time.

The guard goes on what **sets** the flag, not on the flag:

```python
self.too_bright = self.too_bright or (stuck and lit_screen)
```

`... and lit_screen` over the whole expression reads better and is wrong. A card
at full well is a card whose corners are hardest to hold, so the beat on which
the complaint is truest is the beat the tracker is likeliest to have dropped —
and that version takes the notice off the screen at exactly that moment. Nothing
is needed to clear it: the branch above already does, on the first beat that can
measure the card at all. Three mutations, three caught, including the shape that
silences the notice on any rig running `--no-track`.

The controls were left alone deliberately, and it is a real trade. The same
sunlit cradle walks the exposure down to the shortest rung and the gain to its
floor, and the returning phone then needs six beats — **36 seconds**, against an
offer that lives 30 to 45 — to climb back. Gating the *cut* on `has_screen` is
the obvious fix and it deadlocks: a card blown out is a card the tracker cannot
find, so the rig would refuse to darken the picture that is the reason it cannot
see. That is the hole the down-branch already has eleven lines explaining. The
false sentence is fixed; the recovery is measured and left.

### A button that said it had done something it refused to do

*Since removed with the button: ⟳ Re-find was taken off the panel at the
owner's request, and the notice described here went with it.*

Pressing **⟳ Re-find** is the driver saying the outline is wrong. From that press
on, the rig is reading through corners they have already judged bad.

The scanner may refuse. A hand-drawn box is only given up for a screen it can
actually see, and with `--no-track` there are no corners for the press to move
at all. Both refusals went to the log — which is not a place anyone looks from
the driving seat — and the button went on to say **"⟳ re-finding"** regardless,
because the only thing it waits for is a web handler that touches a file and has
never spoken to the scanner. A refused press and a press that worked were
indistinguishable from the seat.

Three changes, and the first is the smallest: the button now says **"⟳ asked"**,
which is the whole of what the POST proves.

The reason rides the heartbeat, as the scanner's own sentence rather than a
flag — the two refusals want different things from the driver, and only that end
knows which happened. It has to be the heartbeat: the commonest refusal is *there
is no screen in view to find*, which is also *no reading is coming*, so any
channel needing a reading would be silent in precisely the case it exists for.
The live page renders it in both branches of `render()`, since the offer that
arrives while the corners are wrong is exactly the offer being read through them.

And it **expires**, after 25 seconds. That is there for `--no-track`, where the
refusal is permanently true: with no expiry the first press would put a notice
up for the rest of the shift, and a notice that cannot be cleared is one the
driver stops reading — which costs the notices that can be. Press again and it
comes straight back.

Nine mutations, nine caught. The ninth is the one worth naming: an earlier round
of eight caught everything and the suite was still wrong, because one of the
eight — deleting the clear-on-success — was run against the browser suite, which
never loads `scan_pi.py`. Chasing that MISS is what found the `--no-track` notice
that could never go away, and one unreachable clear, now deleted rather than
kept as a line no check can fail on.

### A suite that skipped two checks and said it passed

The crop-box suite hands the file the web server wrote to `rpi/cropbox.py`, so
the two halves of that contract are held to one format. Its check count had been
moving between 14 and 16 between runs, which is the only trace it left.

`pythonReadsIt()` returned `null` for "python3 is not here, skip this" — and
`take_request()` legitimately returns JSON `null` when there is no pending box.
Two different facts, one value. So a round trip where nothing was written
reported itself as a missing interpreter, printed a friendly note, and the run
said **All 16 passed** with fourteen of them run.

The outcome is discriminated now: `ran` says whether the interpreter worked,
`value` is whatever it said, and only `ran === false` skips — with the reason
printed, so the next time it does skip there is something to act on.

Still outstanding: the suite binds port 8791 by name, so two runs in quick
succession can collide and one fails. Every other browser suite here takes a
free port from the OS.

### The distance that was on the card and thrown away

The wait-line fix above was found from three mangled fragments that happened to
survive in `places`, because the text itself was not kept. The next shift kept
it — 309 cards, verbatim, off this driver's own phone — and the first question
put to that corpus found a bigger fault than the one it was built for.

**37 of the 309 printed a distance the parser did not take. All 37 for the same
reason, and it was not the OCR.**

The commonest card this driver is shown is the delivery offer:

```
$7.20 Guaranteed (incl. tips) 2.4 mi + 20 min @ Pickup McDonald's
```

The distance and the time are two halves of **one line**. The card's own
separator is an interpunct, and the camera renders it as `+`, `-`, `«`, `™`,
`=`, `.`, `+-`, `-+-` or a stray letter — which looks like the problem and is
not. `LONE_MILES` matches every one of those forms. It was never consulted.

The "20 min" half matched `LEG` and became a minutes-only leg. The lone-distance
branch is guarded by "only when the legs found nothing", and the guard was
written as `not used` — which asks whether any leg was found, not whether any
distance was. So a pseudo-leg four characters away from the number blocked it,
and the distance was dropped.

Three things follow from one dropped number, and all three were visible in the
export:

| | of 309 cards |
|---|---|
| distance printed, not taken | **37** |
| ...of those, rated with no mileage charged | **37** |
| ...of those, held `complete` but never `whole` | **37** |

So the panel showed a **ceiling as if it were a rate** — median 26% high, p90
45%, worst 133% — which is the exact failure the uncosted cap exists to contain,
arriving through the one door the cap cannot see. And it showed it *with a
question mark*, for the life of the offer: never spoken, set aside on the offers
page, and resampled until the card went away, for a reading that had the pay,
the distance and the time and nothing left to learn.

The fix is one word in each port, and it is a rule the file already had.
`legs_short_a_distance` decides what counts as part of a journey: a leg that
states a distance, **or one the card labelled** (`away`, `trip`, `total`). Uber
labels every leg of a ride, so a labelled leg with no distance is damage and
another frame may still fix it; an unlabelled minutes-only token was never a leg.
The lone distance is consulted when nothing that *travels* was found, and
`is_whole` asks the same question of a single token: labelled means half a ride
card, unlabelled means a whole delivery card.

Replayed over the 210 cards that were not truncated — the ones where the stored
text is exactly what the reader saw:

| | before | after |
|---|---|---|
| distance dropped | 31 | **0** |
| held unfinished | 31 | **0** |
| rated with no running cost | 31 | **0** |
| CLOSE CALL | 15 | 6 |
| PASS | 178 | 186 |
| ACCEPT | 17 | 18 |

Almost all of the movement is a hedge becoming an honest PASS. The single new
ACCEPT is a $25.60 GoPuff run over 8.3 miles and 36 minutes: $38.52/hr net of
its own mileage, held at CLOSE CALL before only because the cap was doing its
job on a rate with no cost taken off it.

What the corpus could **not** answer is as much the point. 99 of the 309 cards
sat exactly on the 220-character cap, cut off at the end — where the pickup, the
dropoff and a ride's second leg are written — so re-parsing them gives a
different answer from the one the rig gave, and the rows most worth studying are
the ones the column could not speak for. The cap is 600 now. The check that
guarded it asserted only an upper bound, which any cap satisfies; it now also
holds a real full-length card whole.

### The fifty-dollar offer that was a fifty-cent chip

`find_pay` takes the largest dollar figure on the card, and said so: *"the offer
headline is the largest dollar figure; promo lines are smaller."* That premise
is true of the card and false of the photograph.

Uber prints a chip under the headline saying what part of the total came from
where — `+$0.50 included`, `+$2.39 included for priority`. A decimal point is a
pixel or two through a lens and it is the first thing to go, so `+$0.50` reads
as `+$050`, and fifty dollars is a bigger number than the offer.

Twice on one shift:

| card's real payout | what the chip read as | verdict shown |
|---|---|---|
| $13.08 | **$50.00** | **ACCEPT**, $71/hr |
| $21.06 | **$50.00** | **ACCEPT**, $68/hr |

Two green lights, on offers worth a third of what the panel said. Nothing caught
them. The sane-rate ceiling fires above $200/hr and these sat comfortably under
it — which is the whole difficulty with a plausible wrong number: every guard
here is built to catch the implausible ones. A third card read `+$170 included`
over a real $12.05 and *was* caught, only because $170 over nine minutes is
$1133/hr and no guard was needed to find that suspicious.

Eight of the 309 cards took a chip as the payout. Five of those had no readable
headline at all, so the rig was rating a job on its priority bonus: $1.85 over
25 minutes, reported as **−$7/hr**.

The rule is the card's own grammar, the same way `LEG_TAIL` is: a **plus**, an
amount, and the word the card prints to say what the amount is, **with nothing
in between**. That last clause is the whole safety of it. The headline reads
`$11.42 Guaranteed (incl. tip)` — "incl" is right there too, but "Guaranteed"
sits in the way, and a version that allows twenty characters of slack swallows
the headline instead. Two corpus cases pin that, and the mutation that loosens
it fails on both.

Verified against all 309 cards: three recover their true payout, no card loses
one, and the two ports agree on every row — pay, minutes and miles — which is a
stronger check than the fixture corpus alone can make.

The other five now report **no payout** rather than a small wrong one. That is
the right answer and not a lesser one: their headline never reached the OCR, so
the reading is incomplete, the panel says so, and the accumulator keeps looking.
A rate of −$7/hr derived from a priority chip is not a smaller error than an
honest blank; it is the same error wearing a number.

Across all 309 cards, with this and the dropped-distance fix together:

| | stored at the time | today |
|---|---|---|
| ACCEPT | 26 | 28 |
| CLOSE CALL | 24 | 14 |
| PASS | 257 | 262 |
| refused as doubtful | 2 | 0 |
| held incomplete | 0 | 5 |

The two doubts are gone because the readings that provoked them are now correct
rather than merely distrusted, and five cards that were being rated off a chip
are now honestly unfinished.

### The red run that was nothing to do with the code

`crop.test.js` failed on a parser change:

    FAIL  the scanner reads back the box this server wrote: got null

It had nothing to do with the parser. The three handoff files live in
`/dev/shm` under fixed names, and `take_request()` *removes* the request as it
reads it — so any other process on the machine that calls it takes this test's
box away. A second checkout, a scanner already running, another copy of the
suite: any of them, and the round trip reads nothing and blames whatever was
being changed at the time. It cost the better part of a debugging session, and
the change it accused was innocent.

That is worse than a missing test. A suite that fails for reasons outside the
code under test teaches you to re-run it rather than read it, and the next real
failure gets the same shrug.

`UBERSCAN_HANDOFF_DIR` now overrides the directory, honoured by `handoffDir()`
in server.js and `_dir()` in `rpi/handoff.py` alike, and only when it names a
directory the process can actually write to — a stale line in a shell profile
must not be able to quietly disconnect the two halves of the rig, so an
unusable value falls back to the rule that was there before. The crop test gives
itself a private directory and hands the same one to both the server it spawns
and the python it calls.

It is not only a test fixture. Two copies of this project on one machine — a
development checkout beside the live rig — have always shared those three
filenames, which means a crop drawn on one screen moves the other one's camera.

`test_handoff.py` already ran the real `handoffDir` out of server.js and
compared it path-for-path with the Python; it now does that under the override
too, because an override only one side honours is exactly the
button-that-does-nothing failure the module exists to prevent. Proved by running
the crop test against a loop hammering `take_request()` on the shared path: it
passes.

### Sized for the driving seat, and a column that ate its own frames

**The controls are 52px, not the 44px both platform guidelines give.** That
number is written for a phone held in the hand by somebody looking at it; this
is a tablet bolted to a dashboard, pressed at arm's length by somebody who has
just parked and is about to pull out. The guideline floor is the smallest thing
that works, and the room was there. Text on the offers page — the one screen
that is *read* rather than glanced at — goes up with it: the log rows to 17px,
the payout to 26px, and nothing on a panel below 15px.

Both floors are enforced by `rpi/test_layout.py`, which renders every page in a
real browser at all six panels this ships on. **The floors were raised first and
the CSS made to meet them**, which is how the work stayed honest: 32 failures,
then 12, then 1, then none.

**Neither floor is a flat number, and pretending otherwise broke the 3.5" hat.**
480x320 cannot show 15px labels above a five-row keypad — raised there, the page
went past the bottom of its own glass, and a control out of reach is worse than
a label leaned in for. So the floor is 52px and 15px on a panel with the room,
44px and 12px where there is none.

Two things fell out of doing it:

* **`scan.css` set the scan bar's controls twice**, and the later of the two
  identical selectors won. A `min-height` put in the first rule was silently
  overridden — the exact hazard the comment beside `.bottombar [hidden]` in
  `styles.css` was written about, in a different file.
* **`.scanbar` is styled in `scan.css`, not `styles.css`.** I added a
  duplicate set of rules to the shared sheet before checking, and they were
  dead weight that broke two structural checks. Removed.

**And the `scans` column was eating its own frames.** It was added so the OCR's
disagreements could be measured, and exported joined with `" | "` — while the
frames are OCR of a phone screen, whose icon row and dividers both come back as
pipes. `trim_place` cuts at the first one for exactly that reason.

Measured on the first export that carried the column: **57 of 296 rows, 19%,
split mid-frame**, and the damage is invisible because a fragment of a card
still looks like a card. It is JSON now, which cannot collide with its own
content.

**What that export finally settles.** Two sections up, this file says the
corpus cannot say how many frames the rig really gets per card, because the 604
texts are *distinct* texts and a card read eight times identically appears once.
The `scans` export answers it:

    2 frames   20  (6.8%)
    3 frames    6  (2.0%)
    4 frames  164  (55.4%)
    6 frames   44  (14.9%)
    8 frames   20  (6.8%)
    12+        13

**Not one single-frame offer in 296.** The merge gets four or more looks at 93%
of cards, so every rule in this file that votes across frames is doing real
work — and the "98% single frame" that the deduplicated corpus implied was the
artifact this file warned it would be. The same export shows **zero duplicate
rows**, where 7.6% of the old journal was surplus.

### Six more the same review found, and what they had in common

The first pass on that review fixed four findings. Fifteen survived refutation,
and every one of the rest reproduced exactly as reported. What they published:

| | shown | true |
|---|---|---|
| `(8.L mi)` — a 1 read as an L | **$72.49/hr green** | $63.92/hr |
| the lone vote elects the 10x reading | $25.29/hr | $43.80/hr |
| a replacement card inherits the old one | **$53.49/hr green** | $21.53/hr |
| one truncated frame poisons a card | $17.52/hr uncosted | $13.45/hr |
| losing the total line resets the merge | 2.0 mi, filed twice | 6.0 mi |

**A card with no legs could never be a replacement.** The deadline delivery card
states no duration and no legs, so nothing could line up *or fail to* line up,
and `_is_a_different_card` returned False before reaching any other test. A
genuinely different offer paying the same to the cent inside the twelve-second
window merged into the old episode and was published with the old card's
distance **and** the old card's deadline — and never filed at all, because
`episode` never moved. Such a card states two things that can be compared
instead: where it goes and when it is due. **Both** must differ: one field is
what OCR does all day, which is why both are voted on in the first place.

**A frame that lost the total line was called a replacement.** A card printing
legs *and* a total parses to the total alone, so a later frame that loses that
line reports two ordinary legs, they line up with nothing, and "two legs means a
whole journey" reset the window mid-burst — on a frame that is the same card
read slightly worse. The whole-journey signal is still there; two legs only
count as one when the card on record is not itself a total.

**`lostMiles` is now counted, not ORed.** It is one frame's claim about damage,
and the slot it lands on falsely is the one that never gains a distance: a
pickup-wait line whose tail begins with the *next* leg's bracket once that leg
is truncated away. One such frame stamped the wait line for the life of the
offer. A majority is what the rest of this class does with a field frames
disagree about.

**The lone-distance vote elected the corrupt reading.** One token read twice
arrives as two numbers — the frame that also caught the duration has had its
decimal point put back, the frame that lost both reports the raw ten-times value
— and a tie breaks towards the larger. `milesChecked` then locked it in, because
the minutes came from the good frame and `rate()` therefore never re-checked it.
The obvious fix, folding a ten-times reading back on sight, **is wrong in the
other direction**: a card that really says 24 miles, misread once as `2.4`,
would fold to 2.4 and publish a green accept on a job with ten times the
driving. So the winner is judged against the merged minutes by `check_distance`
— the rule already tuned for exactly this — asked with the winning reading's own
decimal flag, so one frame and eight agree about the same card.

**And the rule could not see the damage it was written for.** `lostMiles` only
inspected the 14 characters *after* the leg match, so it could only ever see a
bracket the LEG regex **failed** to consume. That catches damage on the unit,
`(8.1 m1)`, and is blind to damage on the digits — which is the class the rule
exists for. `(8.L mi)` is a 1 read as an L, which this parser calls the
commonest single confusion there is: `DC` accepts the L, the bracket is
swallowed by the match, the tail begins at the address, and the leg drops
silently out of the journey. A leg's distance group that matched and produced no
number is the same statement, read from the other side.

**What they had in common.** Five of the six are places where a *per-frame*
observation was treated as a fact about the card, or where a rule could only see
one of the two shapes its own damage takes. That is the same mistake as the
missing wire fields one section down: a thing was checked on the path it was
written for and not on the path it actually runs.

Nine mutations, nine caught — including the one that mattered most, whether a
majority is really needed or a unanimity would do. It is: a leg mangled in two
frames of three and merely absent in the third is a leg the card printed a
distance for.

### The stacking advice had never once run in the car

An adversarial review of this session's work - seven independent reviewers, each
finding refuted by a skeptic told to default to "not real" - turned up two
defects that between them made the whole stacking half of the driving screen a
fiction for as long as it has existed.

**The reading did not carry where the job ends.** `Advice.stack` asks
`sameArea(active.dropoff, offer.dropoff)`, and the scanner's payload carried
`places` and nothing naming the two ends. So `offer.dropoff` was `undefined` on
every real reading, `ends` and `route` were permanently null, and the town rule,
the quadrant rule, the ZIP rule and the map link **had never fired in a car**.
Every measurement in the sections above was made on journal rows, which derive
those fields separately and therefore have them.

**The reading did not carry the target either**, and that one published a wrong
answer rather than no answer. `stack()` falls back to a target of **zero** when
it is not given a number, and `worst >= 0` is true of almost every pair - so the
stack line was painted **green, "take both", for pairs that lose money against
simply finishing the order already in the car**. `rate()` has returned both
`target` and `band` all along; they simply never reached the wire.

**Why the suite passed throughout, which is the part worth keeping.** The
end-to-end stacking test spawns the real server against a fake scanner, and the
fake was a hand-written literal that included `"target": 25.0, "band": 15.0` -
fields the real scanner did not send. The comment above it asserted that
readings carry them. The fixture supplied the very field whose absence was the
defect, and the assertions it enabled all passed.

So the fake reading is now **generated by calling the real `emit()`**, and a
short list names every field `Advice.stack` and `withStack` read off a reading.
A hand-written fixture can drift from the program it stands in for; this cannot.
Four mutations confirm it: the target dropped from the wire, the band dropped,
the dropoff dropped, both ends dropped - all caught, where before this the first
three were the shipped state.

`band` is deliberately *not* in that list. `stack()` does not read it, so an
assertion that the wire carries it would pass for no reason - and one
unbreakable entry teaches you to trust the whole list less. It is still emitted,
because the call site asks for it.

**Two more the same review confirmed.** `journal.py` called `find_dropoff` without
the card's text, so the "a place the card labelled Pickup is a pickup" rule
could not run and the commonest delivery card - `@ Pickup Crumbl / Customer
dropoff`, which names no address at all - was **stored with the restaurant as
the destination**, disagreeing with the live reading about the same card. And
`CITY_JUNK` stripped the icon row on the comma path but not on the
street-suffix path, which is the one this parser calls *the case to expect*: a
screen puts the street and town on two lines, `normalize` joins them with a
space, and the town came out as `l Solvane` - which `PLACE_TOWN` cannot read at
all, because its junk allowance covers a single uppercase letter and not a
lowercase one.

**What this says about the rest of it.** Every geography figure in the sections
above - the 39%, the 48%, the town distribution - was measured on journal rows
and is unaffected. But no claim in them about what the *driver saw* was true,
and this file made several. They are corrected where they appear.

### Letting the driver check the map, because the rig cannot

The stack line says what it *checked* — same town, same side, elsewhere — in the
card's own words, because a town and a compass quadrant are all these cards
print. It cannot say how far apart the two jobs finish in minutes, and the
obvious way to fix that is to geocode the addresses and subtract.

**That is the wrong tool, and the reason is the failure mode.** A geocoder run
by this rig turns a misread street into a confident coordinate, and the
coordinate into a distance on the panel: wrong, precise-looking, and silent —
the failure this project refuses above all others. Feed it `Daffodll Ln` and it
answers as readily as for the real street.

Handed to a map instead, the same misreading is **a pin in the wrong place**,
which a person spots instantly and dismisses. The check moves from the machine,
which cannot perform it, to the driver, who can. And no coordinates are needed
at all: the cards name places in words — `Toval Ct & Manchester Ln, Villa Mora` —
and a map takes words.

    https://www.google.com/maps/dir/?api=1&origin=<held dropoff>
                                   &destination=<offer dropoff>&travelmode=driving

So the offers page grows `⚑ pickup`, `⚑ dropoff` and `⤳ route` on every row that
named somewhere, and the driving screen's stack line grows a `⤳ route` between
the two **dropoffs** — which is how far apart the two jobs finish, the half the
arithmetic cannot reach and the half the driver said decides it.

It answers better than the thing it replaces, too: real driving time with live
traffic, where a straight line between two ends is three miles that might be
five minutes or twenty. No API key, no rate limit, no cost. And because the
request is made by the driver's browser rather than by the rig, **no customer's
home address is sent anywhere by the rig itself** — which matters, because these
are not the driver's addresses to hand to a third party, and there are about two
hundred of them a shift.

The ampersand is why this is encoded rather than pasted: **72% of this driver's
distinct dropoffs are cross-streets**, so an unencoded `&` would truncate the
query on nearly three quarters of them.

**It refuses more than it links.** Icon-row scrap, a single letter, a pair of
bare initials — every real place has a word in it, so two letters running is the
floor. A link to a map of somewhere irrelevant is worse than no link: it costs a
press and a moment's belief, and the driver is deciding. Half of real pairs name
one end or neither, and those get no route rather than a route to nowhere.

Eight mutations, eight caught — the ampersand left raw, scrap searched anyway, a
single letter and a pair of initials accepted, a route built from one end, the
route reversed, the route dropped, and the route drawn between the *pickups*
instead of the ends.

**What this does not do:** it is a press, not a number. The panel still cannot
tell you at a glance how far apart two jobs end — that needs coordinates, and
the measurement that would justify them is in the section above. This is the
90% of the value at 5% of the risk, and it may well be enough.

### What holding a line costs, and the two rules that do not work

`Advice.advise` says where to draw the line. It never said what holding one is
*like*, and that is the half a driver actually decides on — a line is a
decision about waiting, and nothing here priced the waiting.

**The fact that reframes it: offers are not scarce.** 1,140 reached this rig
over 26 hours of scanning — **43 an hour**, and **81% of them arrive less than
a minute after the one before**. They are not one card read twice: only 1.1% of
consecutive pairs share a payout and 3.6% share both ends. Declining costs
seconds. So the line is the entire game, and three things about it are now on
the page.

**1. What each line takes, and what it costs in waiting.** Measured between
offers inside a run of scanning, so a break is never counted as a wait:

| hold out for | of what comes past | typical wait | slowest 1 in 10 |
|---|---|---|---|
| $20/hr | 24% | 2 min | 11 min |
| **$25/hr** | 9.4% | 6 min | 33 min |
| $30/hr | 4.8% | 9 min | 73 min |
| $35/hr | 2.3% | 28 min | 2.6 hours |

The lines are the driver's own target and steps either side of it, not a fixed
ladder — a table that ignores the number in their settings is answering
somebody else's question. The last column is the one that decides whether a
line is liveable: a six-minute typical wait with a half-hour tail is a
different evening from one with an eight-minute tail.

**2. The line you set against the line you keep.** These are different numbers
and only one of them is in the settings. The owner's target is $25 and the
median of what they actually ticked is **$30.20** — the top 4.8% of everything
that came past, and worth about $3/hr in the replay. Being too picky is the
failure that hides itself: it looks like standards and shows up only as an
empty evening. Silent when nothing is ticked, because the median of what merely
*arrived* is the market and not a decision.

**3. Where the clock went.** 13.6 of 26.4 scanning hours on a job that was
ticked, so **48% of the time the rig was on, the car was empty**. That is the
number a line is really chosen against. Two things it is careful about:
intervals are **merged**, so a stacked pair occupies the clock once rather than
twice (summing the trips instead gives 15.5 hours and a driver who was 59%
busy); and the clock runs to the end of the last trip rather than the last
scan, which is the rule `replay()` already states.

*And it is a ceiling on idleness, not a measurement.* An unticked trip is
indistinguishable from a break, so every one of them inflates it — the page
prints the count of silences nothing accounts for (8 on the owner's week) and
says what it is. **With no ticks at all it refuses the figure outright**: the
first version announced "100% of the time it was on, the car was empty" over a
driver who had simply never pressed ✓, with a true caveat underneath a false
headline.

**And on 31 ticks neither 2 nor 3 is printed as the answer.** Both rest on the
ticks alone, and a card passed on is the same row as a job taken and never
ticked — so `Advice.ifCleared` works both out again with every card the panel
cleared counted as taken. On the owner's week that is **$24.90** kept and
**11.3%** empty, against $30.20 and 48.3% over the ticks: the page's own rule
turns "too picky" into "the line you keep is the line you set" across that
range, and it was the only sentence on any page telling the driver to accept
more. So the page says as much as the tick count allows, once for both:

- **no ticks** — no line kept, and no share of the clock;
- **some cleared cards unticked** — the line kept as the range every mix of
  those cards allows, the "too picky" / "not what is deciding these"
  instruction only where the whole range gives the same one, the empty clock
  at its two ends, and one sentence under the pair saying why;
- **every cleared card ticked** — nothing is left to mix, and the figures and
  their instruction are printed as above.

The range is not $24.90 to $30.20. The driver took the ticks and *some* of the
191 unticked cleared cards, and the median of the ticks plus only the cheapest
of them falls below the all-cleared figure, plus only the dearest rises above
the ticked one: on the owner's week the mixes run from **$21.79** (the 24
cheapest) to **$36.02** (the 18 dearest), and $21.79 is on the "not what is
deciding these" side. The first version printed the two ends and called the
truth somewhere between them. The empty clock is printed as its two ends and
nothing more, because it is not bounded by them either: a job taken can join
two runs and put the gap between them on the clock, and one cleared card added
alone lifts the ticked 48.3% to 48.7%.

The far end is never a reading of what happened. Nothing is counted as taken
and nothing is written; it is how far the answer could move, and the answer is
withheld when that is far enough to reverse it. A row with no verdict on record
(written before `state` was) counts at the far end, because nothing says the
panel did not clear it. A card the driver marked **Passed** under Close the
shift does not: that is the one thing about an unticked row the record could
not say before, and it is a fact. On the owner's week nothing moves yet — the
one mark in the file carrying `false` is an old ✓ taken back on a PASS card,
and the server reads every `false` that names no surface (`via`) as exactly
that, a take-back, so it reaches the page as no answer at all.
`rpi/test_offerspage.py` asserts the strength at 0, 31 and 222 ticks of one
market, not merely that a paragraph renders.

#### Two rules that were tested and do not work

Both are things a driver would reasonably try, and both cost money. They are
here so nobody builds them.

**$/hr is the right thing to judge on — $/mile would cost 24%.** Replaying the
same shift under each rule, accepting the first offer that passes and then
being busy for as long as it said:

| rule | best it reaches |
|---|---|
| **$/hr at or above $22** | **$19.80/hr** |
| $/mile at or above $1.00 | $16.03/hr |
| payout at or above $7 | $14.25/hr |
| take everything | $13.94/hr |

A payout floor is barely better than accepting everything. Combining rules did
not help either ($/hr ≥ 20 *and* not a shop order came out at $19.18, below
$/hr ≥ 20 alone).

**Do not vary the line by hour — it overfits.** In-sample it looks compelling:
the best line at 12–3am is $30 and earns $29.64/hr where a flat $22 earns
$24.63, which reads as $5/hr left on the table. Held out one night at a time,
fitting on the other four:

| | |
|---|---|
| a line per block, fitted | $19.50/hr |
| one flat line, fitted | $18.93/hr |
| **a plain $22, fitted to nothing** | **$19.76/hr** |

The fitted flat line is *worse* than the unfitted one. Night-to-night swing —
$13.92 to $27.06 across five nights — swamps anything the tuning finds, and
`advise` already gives the humble answer: a plateau of $20–$25, with the
driver's $25 inside it at a cost of 1%.

**What none of this models:** the drive to the pickup. `toPickupMinutes` is
null on all 1,166 rows — Uber states the split positionally and `to_pickup()`
needs the word `away`, which appears on none of them — so every replay figure
above is optimistic in absolute terms. The comparisons between rules are fair,
since the omission falls on all of them equally.

### Where the money is, and the ranking that had to be thrown away

The driver's own request: *"find areas where it might be best to find high
paying rides, the time of day and day of the week likely also a critical
factor."* The map had no answer to that at all — it was a page for checking
whether the rig was right about where the work happened, which is a different
question and a narrower one.

The obvious feature is a league table of the places the cards named. It is
easy, it is what everybody asks for, and **it is noise.** Measured on the
owner's own week, 1,140 counted offers over five driving days, by permutation
test — group the rates, take Kruskal–Wallis H, then deal the same rates back
out into the same group sizes a few hundred times and see how often chance does
as well:

| grouping | groups | offers | p | |
|---|---|---|---|---|
| the place the card named | 19 | 163 | 0.2260 | **noise** |
| ...with a floor of 8 offers | 5 | 79 | 0.9400 | **noise** |
| the **town**, from either end | 9 | 367 | 0.0000 | real |
| the three-hour block *(control)* | 5 | 1,138 | 0.0000 | real |

All of it on the **driver's** clock. That is not a detail: this rig's owner is
at UTC-4, and measuring the same week in UTC puts every offer four hours into
the wrong three-hour block — a census of 382/220/112/0/0/0/254/198 against the
true 196/33/0/0/2/361/201/373, which would have printed "no offers" over the
second-busiest block he works. `Advice.blockOf` reads the local clock, and the
first pass of these measurements did not.

The table that would have shipped reads *Shake Shack $18.57 … Chipotle $7.27* —
a spread of $11.30 between best and worst, which sounds like a finding and is
not: shuffling those same rates at random produces a spread that big or bigger
**36% of the time**. A driver would have crossed town to sit outside a
restaurant picked by a coin toss, on a page that had told them it was the best
one. That is this project's first fault class in the one place it costs a shift.

**The town survives, and survives the objections.** Not one night out of the
metro: restricted to the seven towns seen on four or more separate outings it is
still p < 0.001. Not trip length in disguise either — tested inside each third
of the distance range separately it holds in all three (p = 0.0000 / 0.0020 /
0.0000) with Solvane leading each one, and the best town's median trip is no
longer than the worst's: Solvane $20.07/hr over 9.2 miles against Harrowen
$14.63 over 9.5.

**And some of that spread is the clock.** A town's rate is tangled with *when*
the driver is in it: on the 13–20 Sep week the 12–3am block paid $20.94 and
3–6pm paid $13.99, and **65 of Solvane's 113 offers are in the first** while 43
of Harrowen's 101 are in the second. Ranked raw, Solvane leads Harrowen by
$5.33; held at the same hours the lead is $4.26, the gap from best to worst
falls from **$6.33 to $4.98**, and four towns change places (Marrowick and
Tellmoor, Harrowen and Ivyhame). The town matters (the stratified test is
p = 0.002), and on that week most of Solvane's lead is the town. On an earlier,
smaller export the same correction took the lead from $5.38 to $2.45, more
than half of it the hour — which is why the page computes this every time
rather than trusting either week.

So the ranking is by what is left once the hour is held still: each offer
measured against what its own three-hour block paid across the whole list, and
the permutation confined to shuffle *within* blocks so the test asks the same
question the number answers. The median is still on the row, because what a
town paid is a fact worth having — it is just not the answer to "where should I
go". Once the driver picks a block there is nothing left to hold still, and the
page goes back to the plain median and says the plainer sentence.

`Advice.areas` groups on the town, ranks by that, prints the offers
and the separate outings behind every row — and **runs the test in the page**,
on whatever is loaded, refusing the ranking when it does not beat chance. The
thresholds above are one week of one driver; a constant tuned to them would be
wrong somewhere else without saying so. Running the test costs almost nothing:
the ranks are computed once and a shuffle only reassigns them.

What the driver sees on their own week: nine towns led by Gablemor and Solvane,
*"dealing these same rates out between these same towns at random does this well
under 1% of the time."* Pick a three-hour block and the same page
refuses: on the driver's own clock not one of the blocks he works can tell its
towns apart — 12–3am leaves a single town standing, and 3–6pm, 6–9pm and
9pm–12 come out at p = 0.18, 0.58 and 0.08. The ranking a driver would most
like to have is the one the data will not support, and the page says so rather
than printing it.

**It asks nobody anything.** The grouping is the town the rig read off the card,
never a coordinate, so the ranking is on screen the moment the offers land —
before *Place them on a map* has been pressed and whether or not it ever is. A
lookup may position one of these figures; it may never change one. That is the
rule at the head of `map-view.js`, and it is why this is the one answer on the
page that needs no network.

**Day of week, which is the half that had to be refused.** `AUDITS.md` already
settled against a weekday term in this filter, and the measurement behind that
refusal holds: a 168-hour window holds each weekday-and-block exactly once, so
every occupied cell of that grid comes off a single date. On this week Saturday,
Friday and Tuesday rest on **one outing apiece** — "Saturdays pay $16.82" and
"that Saturday paid $16.82" are the same sentence, and only one of them is
advice.

What is offered instead is the coarsest cut, in the **same box** as the hours
rather than a second box beside it — so picking *weekends* un-picks *9pm–12* and
the grid that was refused cannot be built. Weekend against weekday is 598 counted
offers on 3 outings against 542 on 2, $14.93 against $14.05, and the test puts
it at p = 0.0360 — real, and only just, which is itself worth seeing. The seven-way split needs no special-casing to refuse: the same
floor that guards every other figure here drops a weekday resting on one outing,
and what is left cannot be ranked against itself.

**What it will not tell you**, said on the page: these are the offers that came
to you where you already were. A town you have never sat in cannot appear, and
one you passed through once will not clear the floor. It ranks the places you
already work, not everywhere you could — and no amount of data from this rig can
fix that, because the rig only ever sees the offers that reached it.

### The address the card will not show you until you have taken the job

106 of the driver's 604 offer cards print **"Customer dropoff"** and no address.
Uber does not say where a delivery ends until it has been accepted. That is 18%
of every card the rig sees, and it is what drives **39% of the pairs** where the
stacking advice can say nothing:

    silent: 1 side named no dropoff at all       2968  (30%)
    silent: 2 sides named no dropoff at all       905  (9%)
    silent: a dropoff named, no town read off it  583  (6%)
    silent: both placed, only a quadrant matched  358  (4%)

**81% of the silence is "there is no address to work with."** No parser reaches
an address that is not on the screen, and no geocoder does either — so the fix
is to read the screen that comes *after* the accept. The driver presses
**⌖ Scan** (called ⌖ Dropoff until it was renamed) on the driving screen and the rig reads whatever the phone is
showing as an address.

**The anchor is a state code followed by five digits,** and that choice is the
whole design. It is the one part of a US address that is short, positional and
**checkable**: `GA 90727` is a state and a ZIP or it is not, where a street name
misread by one letter is still a perfectly plausible street name and nothing
downstream can tell. A state that is not a state produces `None` and the panel
says it did not read — the ZIP is repaired from stand-ins (`9O727` is this OCR's
commonest confusion), the state deliberately is not, because repairing the check
is inventing the one token that exists to refuse.

**Why the ZIP and not a geocoder.** A geocoder returns a confident coordinate
for `Daffodll Ln` as readily as for the real one — a wrong distance wearing
decimal precision, which is the failure this project refuses above all others.
A ZIP needs no service, no network in a car, and no relevance score nobody can
calibrate. It is also the right *resolution*: a metro ZIP is a few square miles,
where "same town" in Solvane is a hundred and thirty-five of them and **44% of
this driver's placed dropoffs are in Solvane**.

**The integration that had to land with it.** `PLACE_TOWN` anchors on the END of
a string and a full address ends in a ZIP — so before `PLACE_ZIP` was stripped
first, `area()` of a scanned address returned **null**, and the geography would
have gone *silent on exactly the orders the scan was added to rescue*. Caught by
asking the question before writing the code, not after.

**`same-zip` only strengthens, never vetoes.** Two ZIPs that merely differ are
not evidence of distance — they tile finely, so neighbours are next door, and
concluding `elsewhere` from that would refuse stacks a mile apart. A wrong
`elsewhere` costs a fare; a wrong `near` costs an hour and a rating. So a
fine-grained key is safe for sharpening an agreement and never for manufacturing
a disagreement. How far apart two *different* ZIPs are needs their centroids,
which this rig does not have and will not guess at.

**What the grammar has to do that a regex alone does not.** A real screen puts
the street and the town on two lines, so `normalize()` joins them with a space
and there is no comma to split on. `1234 Daffodil Ln Gorrel Springs` has no
grammar for where the street stops, and the group takes four words back — so the
town reads as `Daffodil Ln Gorrel Springs` and two readings of the same street
disagree about where they are. The USPS suffix list is the break, taken at the
**last** suffix in the group: `Gorrel Springs Rd Harrowen` puts the real break at
the later of two, and so does `Mill Run Ct Harrowen` from the other direction.
Where no suffix is found the city is `None` rather than a guess — per-field
refusal, the same as a leg that keeps its minutes and gives up its distance.

Both ports agree on 772 corpus texts, 5064 damaged ones and 5700 address-shaped
ones. Twenty-one mutations, twenty-one caught — the state check removed, the
state repaired like a number, the ZIP range widened, the ZIP left unrepaired,
the first address on the screen taken instead of the last, the comma requirement
dropped, the split taken at the first suffix, the street loosened to
anything-but-a-comma, the street reaching back over the previous address, the
icon row left in front of the town, the ZIP stripped but not reported, and every
way of making `same-zip` say more than it should.

**What is still open, and it is the honest part:** none of this has met a real
post-acceptance screen. The shapes above are reasoned from what a US address is,
not measured from what Uber draws, and the one that decides the layout — whether
the full address appears at accept or only after pickup — is unanswered. The ZIP
anchor survives almost any layout; the street/city split is where a surprise
would land.

One real post-acceptance screen has met it since, and it was the surprise:
**Uber's Trip Planner prints no ZIP at all** — `4821 Kestrel Dr` over
`Harrowen, GA` on the rig's own photograph (name and house changed). The rig's
read path on that live view gave `find_address` → `None`, so ⌖ over a planner
answered "not read" with every stop on the screen. See the next section.

#### Uber's Trip Planner, read when ⌖ is pressed

After an accept the driver can open Uber's Trip Planner, which lists the trip's
stops in order — several pickups and dropoffs when orders are stacked — each a
block of `Pickup • N order(s)` or `Dropoff • N order(s)`, a name, `Expected by
4:18 PM`, and, while the block is open, `Address` with a street line and a
`Town, ST` line. `offer_parser.find_planner` (and `findPlanner` in the browser
port, held to the same corpus) reads it by that grammar: every stop in screen
order as `{kind, orders, name, expectedBy, street, city, state, zip, line}`,
the time through the one `time_of_day` the delivery deadline uses, every field
that does not read `None` and never guessed.

**`find_address` is not loosened.** Free text still needs `, ST ZIP`; an address
without one is taken only where the planner labels it, inside a block it headed
as a stop. Over the owner's week, 6,657 frames and stored texts, nothing carries
a stop header, the title, `Expected by` or a line opening `Address`; the 367
that carry an order count all have it in brackets, DoorDash's `Wasabi (2
orders)`, which the header refuses. Parse and rate are unchanged on all 6,657 in
both ports.

**The letter after the street.** The rig read `Address he` / `4821 Kestrel Dr S`
/ `Harrowen, GA E`, and the street on the phone ends at `Dr`: the three tails
are the screen's scroll bar, which sits at the right edge beside exactly those
lines. A single letter after a suffix is also where a quadrant goes — 7 of the
week's 1,802 distinct places carry a real one (Vosk Pkwy N and S, Wicketts
Forge Dr E and W) against 508 with NW/NE/SW/SE — so the word alone cannot
decide. The town line can: a tail after its state that is not a ZIP is the
same column marking it, and then the street's lone letter is dropped; with a
clean town line it is kept.

**The line has no state without a ZIP.** `Advice.area` takes the town off the
END of a place and strips only `, ST ZIP`, so `4821 Kestrel Dr, Harrowen, GA`
gave it no town — measured, `area()` is `null` on it — and the geography would
have gone silent on the very address ⌖ was pressed for. The line is `4821
Kestrel Dr, Harrowen`; `state` is still a field.

**What the scan loop does with it.** Its destination only under a press, off the
whole-screen read — the existing rule followed rather than widened:
an unprompted sighting is taken only under the strict ZIP grammar, and this is
the one place that grammar is loosened. A planner answers the press at once on
its own `planner` line (no `ready`, no rate, no pay) and closes the window.
`planner_destination` decides whether one of its stops is the order in the
car's end, and when it is not, says why in a word on that line:

* **`dropoffs`** — two or more on the screen. Nothing on it says which is the
  order in the car, and the planner lists them in driving order, not the order
  they were accepted. On a planner `find_address`'s own answer is not taken
  either, asked or not: it would be the last ZIP address printed, one of two
  customers chosen by layout, and unprompted it would go out as a sighting.
* **`list`** — one dropoff, but the rig could not see both ends of the list.
  The count is of the dropoffs on the SCREEN, and on the rig's own live view
  of a planner one open stop's card is 308 rows of a 695-row list: two open
  stops fill it, and the one dropoff left on the glass of a longer trip may be
  another customer's door, with the other under the bar of buttons or scrolled
  off the top. So `offer_parser.planner_bounded` (and `plannerBounded`) asks
  for both ends: the `Trip Planner` title with the first stop's header
  straight under it, and `Waybill` — printed under the stops, outside their
  card — after the last header. Through the read path, the whole live view
  lost `Waybill` and all five crops of it to the phone's glass (which is what
  the screen box is) read it, once as `Waypbill`. That it follows the LAST
  stop and not each one is read off where it sits on the one planner
  photographed, which had one stop; a stacked one has not been seen.
  Both ends on the glass are still not enough when the reader lost a stop's
  header between them: its lines fall into the stop above, and the dropoff
  left may be the other customer's. So a block holding two "Expected by"
  lines makes the page unbounded (`planner_ends`, `plannerEnds`), and
  assemble.js's `listShort` says `list` too when the pickups' "N orders" add
  up to more than the dropoffs' — the header lost with its time — and then
  files no lone dropoff either.
* **`address`** — one dropoff, list seen whole, but its street or its town did
  not read. A town alone is not filed: a map asked for "Harrowen" puts a pin
  in the middle of Harrowen.

Otherwise the address goes out as an ordinary `dropoff` line and is filed by
the one path every destination takes.

**`dropoffs` with ONE ✓ Took is a route, not a question** (the owner's decision
of Nov 2026, after a snap where one Took covered two stores and three
customers and the end waited 46 s for a read that showed the last stop alone,
past two ⌖ presses that could not answer). server.js asks
`Assemble.heldTrip` after every planner line merges into the hold: the list
the hold keeps, with two dropoffs or more, is that order's trip, its end the
latest "Expected by" once a read has shown `Waybill` under it, every door on
`drops` in the planner's order (cue `route` on the mark row). A ⌖ press over
the planner is now mostly unnecessary on Uber; it still answers as above, and
a pressed end is never replaced. With two Tooks the doors are still each
order's only on a cue, and the order's own time is one (`Assemble.dueEnds`:
its card's minutes after the accept against each stop's "Expected by", read
twice in the four minutes after the Took, clear of every other stop by four
minutes; cue `time`).

**Read without a press, while an order is held.** Asked for after a shift,
and for navigation screens after that. server.js writes `.holding.json`
(`{until}`, the moment its `holding()` lets go — `holdEnds`) whenever the order
in the car changes, and removes it when none is; `order_held` in scan_pi.py
reads it. While it says yes, a card-box read that shows what `auto_read_for`
names — the planner's stop grammar or furniture (the box on the rig is the
bottom half of the screen and has never caught the title), Uber's navigation
(`uber.nav`), or an address under a "Deliver to" or "Dropoff" label in its own
block — asks for one whole-screen read, at most one every `SCREEN_AUTO_EVERY`
(10 s) whichever kind asks. That read sends its `sighting`, and the planner
line too if a line of it is the `Trip Planner` title
(`offer_parser.planner_titled`), with `asked: false` and the same `unfiled`
word. It sends no `dropoff` line of its own: whether the read gives the order
its end is the assembler's, off the sighting — the planner's one dropoff
(`planner`), or an address under a "Deliver to" or "Dropoff" label (`nav`,
`navCandidate` in assemble.js: never over a ⌖ press or an end the screen gave
before unless it is the same street read fuller, never read before the Took,
never off a store's navigation or as any held order's pickup, and with two
orders in the car only on a cue). Uber's opened navigation sheet — the
customer's name, the street, the town and `Dropoff type` under them — counts
as labelled (the owner, 14 Oct; `sheet_dropoff` in both parser ports), and on a
frame typed `uber.nav` with no payout the bar ("6 min · 1.7 mi") is taken out
before the frame may be called an offer (`screen_address`). Replayed over the
12 Oct shift's screen rows against the orders ticked, 4 of the 18 orders held
while navigation was read got their destination this way; no explicit "Deliver
to"/"Dropoff" label sat over an address. See `navStops` and `sheets` in
tests/fixtures/cases.json.

The navigation's own banner — the black band at the top that prints where the
leg ends — is read too, since 12 Nov: on a whole-screen read typed `uber.nav`
in the light theme, `pipeline.read_nav_banner` finds the band (the longest run
of dark rows in the top 40% of the screen) and reads it again inverted, scaled
1.5x, because the whole-screen read is told not to retry white-on-black and
turned it to marks. Its door goes on the sighting as a dropoff (label
`banner`) only in a customer's shape (`nav_banner` in both ports: a street and
"Town, ST" with no ZIP, no store's bracket, no "pick up" on the band or the
screen; `navBanners` in cases.json), and the assembler files it as it files
the sheet. On the 12 Nov snaps it read the destination line on 5 of 5
navigation frames warped from the sensor, for 0.31-0.47 of the whole-screen
read's own time on the development box (0.6-1.8 s more on the Pi, an estimate
from that ratio, once a `SCREEN_AUTO_EVERY` at most). It is not an accept detector — it
needs "✓ Took" pressed first — and it touches nothing on the phone.

**Where it goes.** server.js puts the stops, with that word, on the order in
the car (and so on `/api/status`, for a panel reloaded mid-delivery), and
takes them off again at the moments the driving screen forgets them — a ⌖
press, a different offer on the record, the order going (`forgetPlanner`).
They were kept until another planner replaced them at first, and a reload after
a two-dropoff planner and a press that read the order's end brought back "2
dropoffs: end not guessed" beside a green button. The read end itself stays on
the order: the stack line uses it. It writes one
`{v:1, kind:"planner", id, seq:1, at, stops, asked}` row per planner — the same
stops pressed again inside `PLANNER_SAME_MS` (five minutes) are one row — and
only when the scanner's line says `keep`, which is false under
`"keepPlaces": false` and under `--no-journal`: the stops are customers' names
and front doors, and this server does not read the scanner's settings. Nothing
reads those rows back: the fold and `resume()` skip the kind, and the sync
carries it on its `id` and `seq`.

**One stop, however many ways it was read.** The pages a hold keeps are
merged (assemble.js `mergePlanner`), and a stop read twice is kept once — by
its name and time, by its door, by its name a few minutes apart. The owner's
snap of 31 Oct held TWELVE dropoffs for a trip of three: the scrolled reads
lost a house number's first digits at the screen's left edge, misread one
digit, read "Bivd" for "Blvd", mangled the customer's name and slid the time
a minute, all at once, and each slip was a stop. `slipStop` now calls two
stops one when they are the same kind on the same street, the numbers equal,
one ending the other (two digits at least), or one digit apart at the same
length (three digits and more, and only with both names read), or both at
once — "416" for "2416", the first digit lost and one misread (three digits
and more, again only with both names read and agreeing), the times
within five minutes or missing, and the names not two people — initials that
differ are two people, and so are two words more than an edit per three
letters apart. "Pat Q." and "Jules K." at one door due the same minute stay
two. The door kept is the full number, never the digits the edge left, and
between two numbers a digit apart the one read more often (`doorReads` on the
stop). The merged list is also run against itself, so a hold already holding
the slips heals at its next read — and a hold restored from disk when the
server starts heals then, rather than showing its slips until the scanner next
reads the planner.

**The add-on's door off the list the hold keeps.** On the same snap the
add-on's card printed "<Name> Place Bivd, <Town>" with no house number, the
held list's last dropoff was "<n> <Name> Place Bivd", and the add-on still
had no end: every read that showed its door was a ⌖ press, which with two
orders held is the chooser's, and the chooser closed unanswered. So after
each planner read merges into the hold, the merged list is asked by each
card's street alone (assemble.js `heldPlanEnds`, server.js `heldPlanFiled`):
an order whose end the screen has not filed is given the one dropoff on its
own card's street — exactly one there, not another order's filed end, no
other card naming that street, the same town — filed as an unprompted
planner door is, cue `cardStreet`. Never by position: a card that printed no
street is given nothing, even with one dropoff left over. And once every
order of the app has an end the screen filed, the planner's "N dropoffs:
end not guessed" is not said any more — it was true of no order in the car.

**DoorDash's pickup screen after an accept.** Taken, a DoorDash order's
store screen can look like the place popup an offer card opens: "Pickup
from / <Store> / Order includes / <items> / <door> / <town> / Directions"
(the snap of 31 Oct, 19:14). The words "Order includes" are its own — the
popup's five reads on file have none, and nobody sees an order's contents
before taking it — so that screen types `dd.pickup`, as "Pickup for <name>"
does, and is no popup: its door (`dd_pickup_door`) goes out on the
`pickupSeen` line and is filed as the one DoorDash order's pickup, never a
dropoff and never onto a card being screened. The offer's own popup types
`dd.placePopup` as before.

**Only a door is a door.** The house-number line after "Pickup for <name>"
must END on a street type — a road's number ("Hwy 63"), a quadrant, the
town's comma or a suite after it at most — and be no count of minutes or
items (`_dd_door_shaped`). Until 6 Nov any number and words were taken:
"9 min to complete" or an item's "2 Chicken Sandwich" went out as the
store's door and were filed over the card's pickup, and the right door read
next could not replace them. The server now lets a door on a typed street
replace a pickup this screen filed that names none (`typedDoor`), so a hold
written by the old build mends at its next read.

**On the glass.** The driving screen lists the stops in the card between
offers, when it otherwise holds only the phase and the notice (not while the
rig is aiming), one line each — `▸ Dropoff by 4:18 · Pat Q. ·
4821 Kestrel Dr, Harrowen`, kind and time first because the 3.5" hat's scene
picture has about thirty characters and the name ahead of the time pushed
`by 12:05` into the ellipsis — at most four (three and "+ N more"), with the
scanner's word under them in the panel's own: "2 dropoffs: end not guessed",
"list cut off: end not guessed", "dropoff address unread" (the button's title
says each in full). That line goes the moment the order has an end on the
button, whichever read put it there. The notice comes first: the stops are a
line apiece that does not shrink, so on the 3.5" hat they took the notice's
room until it showed nothing; now they give way a line at a time from the end,
each counted, down to one line saying how many stops were read. A card being
judged takes their room back, and they are forgotten at the seven moments the
destination is (`forgetDest`). Proven in `rpi/test_layout.py` at 1024x600,
800x480 and 480x320 in both pictures, with four stops and each of the three
lines under them, and again beside a dead journal's notice.

**Not on the map, apart from the one it files.** map.html and the panel's map
plot an offer's two ends and the end of the order in the car, and the one
dropoff a planner files reaches both by that path, as a mark row on the held
order. The other stops have no offer to ride: the planner does not say which
order a stop belongs to, so a pickup or another customer's dropoff put on the
held order would be the wrong attribution `planner_destination` exists to
refuse, and plotting them on their own is a new map feature, which this was
not asked to build.

...and since the owner asked for it (the snap of 31 Oct: "the addresses do not
need to be linked to the order, it just needs to be mapped. Though it would be
helpful if it optimized the shortest/fastest route"), the PANEL's Map view
plots every planner stop that has a door, whoever's it is, without filing it
on anyone (map-view.js `plannerDoors`, live.html `plannerRun`): each searched
on the NucBox in the held card's disc, pinned as a ring lettered as the app
lists it (P2, D3) where no other mark already stands for it, faded "≈" where
only its general area was found. With the car's fix and every stop still
ahead placed at its door, the router's table of drive seconds between them
(OSRM's `/table/v1/driving`, relayed as `/api/nbx/table`, at most ten points)
picks the fastest order a delivery can drive — a pickup before any dropoff it
may be for; where the planner does not say whose a dropoff is, which is
nearly always, every pickup not yet collected before every dropoff — tried
exhaustively up to eight stops, else nearest-first then 2-opt
(`fastestOrder`). The order is drawn as a thin dashed sky-blue line with each
stop's place in it beside its pin, and said after the caption: "fastest
order: P1 P2 D3 D1 D2 · saves 6 min vs the app's", or "app's order is already
fastest". The minutes are the router's own free-flow drive time, the figure
the on-time hint already stands on; with the router down the order is by
straight line and said in miles, "shortest order (straight line): … · 1.2 mi
less than the app's", never as minutes. Kept per set of stops and car
position (to ~100 m), so the NucBox is asked once per set and move. Advice and
drawing only: no stop of it is posted or becomes an order's end, the GPS drop,
a finish or a figure, and the map and caption are unchanged on a trip whose
doors are all already marked and whose app order is already the fastest.
A door the car has finished at leaves the order and its "saves N min", which
then run from the car through the stops still ahead: only on positive
evidence — an order put down at its door by the GPS or by the app's
completion screen, a Drop's watch finished at its door (the server's
`dropsPassed`), or a GPS stop of a minute at a door the map placed at its
door, then the car gone 300 m. A press of Drop is not evidence (orders are
dropped early on purpose), and neither is driving past.

#### A read that outlived the window it went out in

`digest()` judged the window by `time.time()` at the moment the reading LANDED.
A read is over a second on a Pi, so a window closing while one was in flight
threw the answer away: the read went out with the window open, found the
address, and arrived a second past the deadline to be told it was too late.

And it is the worst second to lose. The driver who took a moment to get the
destination up is exactly the driver whose address is found by the last read of
the window — the case the window exists for.

The reader now carries the launch time back on the finished read, and the window
is judged by when the picture was **taken**. That is the only clock the far end
can honestly use.

**The check for it was vacuous first, and that is worth writing down.** The
harness replaces `time.sleep` with one that caps every wait at 10ms — which is
how the loop gets driven quickly — so a stub calling `time.sleep(1.6)` to stage
a slow read staged nothing at all. The test asserted a destination came out, one
did, and it passed for reasons unrelated to the thing it was testing. The
mutation survived all 245 checks.

It now holds the genuine `time.sleep`, captured at import before anything
patches it. Clean: 245 pass. Mutant: `a destination found by a read that
outlived its window is still the answer: got 0 want 1`.

This is the same defect class this file keeps recording, written while hunting
it: **a check that cannot fail is worse than no check, because it is counted.**

#### …and the button for it could not be reached on the path it was built for

Worth stating plainly, because it is the third time in one sitting: the scanner
end worked, the server end worked, both were tested end to end — and **the panel
never opened the door**.

The flow this feature exists for is exactly one sequence. The driver accepts on
their phone. The card vanishes from the mount. They press **Took** on the panel.
*The destination is on the phone right now.* That is the moment.

But `holdingNow` in `live.html` was only ever set from a **reading**:

    if (msg.ready) { holdingNow = !!msg.holding; showDrop(); showDest(); }

and there is no reading — there is no card. `/api/status` is fetched once, at
page load, and never polled. So `#drop` and `#dest` stayed hidden until the
**next** offer card arrived, by which time the phone is showing that card and
pressing ⌖ Dropoff photographs the wrong screen. The one feature built for the
18% of cards that print "Customer dropoff" and no address could not be used the
way it was designed to be used.

Marking is the only moment the panel can learn this in time, so `/api/offers/mark`
now answers with `holding` — through `holding(Date.now())` like everything else,
so a hold the server has already expired does not put a button back on the
panel — and the took handler reveals both controls from it, believing the server
rather than the press.

**What the test had to do to be worth anything.** The existing browser check
already pressed Took, and its route stub answered `{"ok":true}` — which is
precisely the shape that hid this. The stub now returns `holding`, and the two
buttons are measured **on the glass** after the mark: on screen, sized, not
`display:none`, not scrolled off. Reverting the handler fails both.

#### The tests covered every piece of this and none of the path

A review made the point by breaking it. Replace the body of the request branch
in the main loop with `pass`, and the branch at the top of `digest()` with
`if False and …`, and the button is completely dead — the press clears the
request file and the rig never reads or emits a destination. `test_scan_pi.py`
still printed **"All 232 main-loop checks passed"** and exited 0. `/api/dropoff`
and the server's handling of a `dropoff` line had no test whatsoever.

Every piece *was* covered: `dropoff_requested()` takes a request exactly once,
`DROPOFF_WINDOW` is a plausible number, `emit_dropoff()` writes a line with
nothing on it that could be mistaken for a verdict. Covering the pieces is not
covering the path — the same lesson as the wire fields, arriving from a
different direction.

Three separate pieces of wiring have to hold, and only the middle one explains
why the fix is not just "read once when the button is pressed":

| | |
|---|---|
| the press opens a window | the request branch in the loop (`take_requests` now) |
| **the window keeps taking reads** | the beat beside the resample beat |
| an address found there goes out | the branch at the top of `digest()` (now decided in `destination`, sent by `tell_screen`) |

The screen showing a destination is a **navigation** screen. It does not move,
so the motion gate scores it as nothing happening and produces no reads at all.
Without that beat the driver presses the button, brings the address up, and the
rig never looks. So the test drives a **still, blank** camera with a reader that
shows the wrong screen twice and then the address — every read in the run is one
the window asked for, and the destination is found on the third.

The server end is driven the same way `test_stacking.py` already drives the
stack: a real server, a fake scanner on the stdin contract, and the destination
line **generated by the real `emit_dropoff()`** rather than written out by hand
— the fixture rule that caught the `target`/`dropoff` wire defects. Its own
handoff directory, so the button's only effect — a file — is somewhere the test
can look for it, and so a scanner running on the same machine cannot eat the
request.

One collision is worth naming, because the shape of the payload is what survives
it. **Every reading on that same stdout already carries a `dropoff` of its own**
— a cross-street off the card, as a plain string — and the fake scanner sends
one five times a second. The server tells the two apart by `.line`, not by the
key. Told apart by the key, a scanned address would be overwritten by a
cross-street belonging to a different card within 200ms, and the test asserts
exactly that it is not.

Sixteen mutations, fourteen caught, starting with the reviewer's own two: the
press does nothing, the digest branch never fires, the window opens but is never
read through, the window never closes so the next screen overwrites the answer,
the request is never taken so the button fires forever, nothing is emitted, the
button writes no request or writes it where the scanner is not looking, the
answer never reaches the order in the car, it is stored but not marked as
scanned, and the page is never told.

**And the two that lived were worth more than the fourteen.**

The first was small: *the press does not force the first read.* It is nearly
equivalent — `last_dropoff_read` starts at zero, so the beat further down the
loop fires on the same pass anyway. Nearly, not quite: a *second* press within
half a second of the first window's last read would wait for the beat. Half a
second, not worth a timing-sensitive test, and now written down in the code so
the line is not deleted as dead on the strength of the first press alone.

The second opened up a real defect.

#### One question, four different ways of asking it

The mutation was *attach the destination even with nothing in the car* — invent
an order for the address to land on. It survived, and the reason it survived was
the interesting part: the test asked `/api/status`, which answers through
`holding(now)`, and `holding()` refuses an object with no positive stated time.
The fabricated order was invisible *exactly where the assertion looked*.

Following that back, **four places read `scanner.holding` raw** while everything
else asked `holding(now)` — and they are not the same question. `scanner.holding`
is the slot; `holding(now)` is "is an order being carried *right now*", and it
expires one whose stated time has run out, plus half again, plus ten minutes.

| | reads the slot | should ask |
|---|---|---|
| the scanner-read attach | `if (scanner.holding)` | `holding(now)` |
| `/api/dropoff` | `holding: !!scanner.holding` | `holding(now)` |
| `/api/delivered` | `wasHolding: !!scanner.holding` | `holding(now)` |
| un-marking an offer | `scanner.holding.id === note.id` | `holding(now)` |

So an order the panel had already forgotten was still an order to three of these.
Press **⌖ Dropoff** and the page says yes, there is a job to attach this address
to. Press **dropped off** and it says you put one down. Neither is true, and the
screen in front of the driver has been showing no order for an hour.

**Why it had never been caught, and it is two obstacles rather than one.** Ten
minutes of grace is ten minutes of waiting, so every path was only ever checked
on orders plainly still alive — `HOLD_GRACE_MS` is now settable, the way
`SCANNER_SILENT_MS` already was, and the suite runs with it at zero. And a live
scanner sends a reading five times a second, every one of which goes through
`withStack` and therefore through `holding()`, which expires the order as a side
effect — so within 200ms the raw slot is null too and the two ways of asking
agree again. The fake scanner needed a way to go **quiet**. That is not a
contrivance: a camera side that has died, with no panel open polling it, is
exactly the shape of the real failure.

One more trap, met twice while writing it: `holding()` **nulls** an expired order
as it answers, so the first endpoint asked properly hides the difference from
every endpoint asked after it. The checks now use one order per question, each
asked first.

Eight mutations of the corrected code, five caught, and **three are equivalent
by construction — which is what the fix was for**: with every reader asking the
same question, an invented order is unreachable, a field written onto an expired
one is unreachable, and un-marking reaches `scanner.holding === null` down both
paths (the raw version nulls it; the correct version's `holding()` already did).

### A guard that could not fire, because the damage removed its own evidence

`legs_short_a_distance` exists for one failure: a two-leg journey where one
leg's distance did not read, so the sum is a whole journey's *time* against part
of its distance. The missing miles are missing **cost**, so the rate comes out
too high — the one direction that turns a pass into a green accept.

It fired on **one of the driver's 604 cards**, and on **none** of 1080 readings
with a leg's distance deliberately broken. Not because the damage is rare, but
because of what the rule counts. A leg is part of the journey if it states a
distance or if the card *labelled* it one, and `LEG_TAIL` is a word list —
`away`, `trip`, `total`. This driver's ride cards do not use those words. They
label a leg with an **address**:

    $21.08   5 min (1.8 mi) Grace St & Main St, Tellmoor
             12 min (8.1 mi) Oak Ln, Harrowen

Both legs count as travel purely because they carry distances. The moment one
loses its distance it drops out of the set the rule counts, the count falls to
one, and the rule returns False. **The damage removed the evidence of itself.**

What that cost, measured: of 1061 readings with one distance broken, **845
published a higher rate than the truth with nothing flagged, and 289 crossed a
verdict boundary** — a $17.30/hr pass shown as a green $29.34/hr accept, a
$22.50/hr close call shown as $34.36/hr.

**The third clause.** A leg is also part of the journey when a distance is
printed beside it that did not read — a bracket sitting where the distance
should be, on a leg that has none. That is grammar, not vocabulary, and it is
what a wait line, a promo chip and an ETA badge do not have.

The whole rule is in where the bracket sits. It must be the **first** thing
after the minutes:

    20 min (7.3 m1) trip                    <- the bracket is this leg's
    Avg. wait time at pickup: 1 min 9 mins (2.6 mi) Wedgemarsh Rd

A bracket appears in the wait line's tail too — it belongs to the leg after it.
Searching the tail loosely fires on **43% of clean cards**, which is worse than
the version this rule already rejected for firing on a third of them. Anchored,
it fires on 3%, and every one of those is an `Add a delivery` card whose
distance really is printed and really did not read.

**The measurement that changed the design.** The first version also required a
digit inside the bracket — a second belt, and a hole: the number is exactly what
the damage removes, so `9 min (~ mi)` carries no digit to find. Over 3466
readings damaged four different ways, the digit clause **halved** what the rule
caught, 2096 down to 1052, and bought nothing — both versions fire on zero of
the 604 clean cards. It was measured against one kind of damage and would have
shipped looking fine.

**What it does:** 845 optimistic-unflagged readings fall to 337, and the verdict
crossings from 289 to 109. Not one clean card is newly doubted. Both ports agree
on all 771 clean and 5064 damaged texts, every field.

**What is left, and it is now the bigger half:** 335 of the remaining 337 have a
**single** leg, which the rule exempts on purpose because a single leg can be a
total — `$7.09 34 min total` states no distance and is a whole journey by itself.
`lostMiles` can tell those apart too, and that is the next piece of work rather
than a clause bolted onto this one.

#### …and that piece of work, done

The exemption was never about the **count**. It was about not being able to tell
a total from a leg whose distance failed to read — and `lostMiles` is exactly
what tells them apart: a total prints no bracket where a distance would go, a
damaged leg still has one.

So the single-leg case is now asked the same question as the rest, plus one
guard:

```python
if len(legs) == 1:
    return bool(legs[0].get('lostMiles')) and miles is None
```

**The `miles is None` clause is the whole risk, and it is not a belt.** The
`Add a delivery` cards have one leg whose distance did not read *and* a lone
distance the branch further down `parse()` recovers a few lines later — so they
end up with the **right** number. Doubting those would throw away a good
reading, which this project treats as exactly as bad as publishing a wrong one.

That is also why the call **moved**. It used to sit beside the leg sum, where
the only distance in scope is what the legs carried; on an `Add a delivery` card
that is `None` for a few more lines and the rule would have doubted every one of
them. It is now asked below the lone-distance branch and below `check_distance`,
where `miles` is what the reading actually ended up with. The merge had to move
the same way — `accumulate.py` asks it of the **merged** distance, not of the
merged legs alone, and that is a second place the same mistake was available.

**What it does,** measured against four kinds of OCR damage rather than one:

| | |
|---|---|
| damaged readings still publishing an optimistic rate that it catches | **828** |
| readings it newly doubts that were **not** optimistic | **4** |
| clean cards newly doubted | **2**, and both are genuinely damaged — `(g3 mi)` and `(+0 mi)` — and already carry no distance |

The four it clips are the cost, and they are cheap: every one shows the *same*
rate before and after (`$16.29 no → $16.29 no`, `$24.15 warn → $24.15 warn`), so
what changes is a doubt marker, not a verdict.

Twenty-three mutations, twenty-three caught, across both ports and the merge —
the clause removed, never fired, always fired, the `miles` guard dropped,
inverted, and (in JavaScript) narrowed to `null` so a missing argument slips
past; `lostMiles` dropped, `labelled` swapped in for it, `isTotal` made an
exemption; `parse()` not asking, asking without the distance; `is_whole` asking
without it; the merge not asking, and asking without the merged distance. Three
of those survived the first run — the two "a caller that forgets the argument"
mutants and the merge one — and each got a fixture rather than an argument.
`legsShortADistance` is exported from the JavaScript port for that reason: every
shipping caller passes `miles`, so nothing reachable through `parse()` exercised
the default, and a default nothing exercises is a default nobody checked.

Nineteen mutations of twenty caught, across both ports and all three hops the
field takes — the clause removed, the anchor dropped, the anchor loosened to let
another leg's minutes through, the digit clause restored, the field forced true,
forced false, set on a leg that has its distance, dropped from `legDetail`,
dropped from the merge, and ANDed there instead of ORed. The survivor is the
gap width, `{0,3}` against `{0,8}`: **zero differences across 4070 readings**, so
it is arbitrary and is written down as arbitrary rather than pinned by a fixture
invented to make it look otherwise.

### The decimal point that belonged to a number it was no longer attached to

Three fields on a merged reading were still being taken from whichever frame
arrived last. Two of them decide whether the distance may be divided by ten:

* **`milesChecked`** says a duration stood beside the distance when
  `check_distance` ran, and it is the gate on `rate()`'s second attempt. It is a
  fact about the *merged* minutes, so a frame that lost the leg and arrived last
  could report `False` on a window that had a duration — opening a recovery on
  the **sum** of the legs, which is the one thing the merge deliberately
  forbids: dividing a sum by ten is not a correction any single misread can
  justify.
* **`milesHadDecimal`** says the card printed a point, which is what stops a
  card that really reads `10.0 mi` being "recovered" to `1.0`.
* and the **lone distance** — the one no leg claimed, the `Add a delivery`
  shape where a plus inside the bracket defeats the leg's own distance group —
  was not voted on at all. Everything else that moves money is: the minutes, the
  legs' distances, the item count, the deadline. This one was whatever the last
  frame said, and it is the one number with no leg duration beside it for
  `check_distance` to catch a misread with.

**Voting is not enough, and the obvious fix is wrong.** The natural move is to
OR `milesHadDecimal` across the window, the way `hasTotal` and `labelled` are
ORed: one frame seeing the point is enough, and losing it is what a glare frame
does. That is right for a distance off the legs and **backwards** for a lone
one. Take a card printing `2.4 mi`, read as `24 mi` by three frames of four.
The vote publishes 24 — and the single frame that saw the point would, under an
OR, be enough to tell `rate()` the card printed one, which is exactly what
forbids recovering the 24 back to 2.4. The flag would use one frame's evidence
of the error to block the fix for it.

So the point travels **with the winning reading** rather than across the window:
`self.lone_miles` tallies `(miles, had_decimal)` pairs, and the published flag is
what the frames that read the winning value said. It comes out right in both
directions — if 24 won and none of those frames saw a point, recovery is allowed
and lands on 2.4; if the card really says `24.0` and one frame dropped the
point, the frames that read 24 still carry it and recovery stays forbidden. A
distance off the legs keeps the OR, where it decides nothing: a leg carries its
own minutes, so `milesChecked` is `True` and `rate()` never asks.

**Reach: zero, measured twice.** Replaying all 604 real frames through the
accumulator in their recorded time order, before and after, moves **not one of
604 readings** on any of sixteen fields, nor the verdict, nor the rate. Planting
the damage this exists for — the decimal point stripped from one, two and three
frames of the same card, 559 damaged replays — gives the identical 545 repaired
/ 1 flagged / 13 wrong before and after. This is a hole closed, not a bug
repaired, and the tests are synthetic because the corpus cannot reach it.

**Why the corpus cannot reach it,** and a caution about a number this file will
not print: these 604 texts are *distinct* texts, one per journal row after
deduplication, so a card read eight times with the same result appears once.
That makes almost every offer in this corpus look like a single frame, which
would say the merge is idle on 98% of cards — and it is an artifact of the
export, not a fact about the rig. The `scans` column added on 2026-08-30 keeps
every frame; it is what will answer the question, and until it does the question
is open.

Twenty-three mutations, twenty-three caught: the flag reverting to the last
frame, `milesChecked` reverting, inverted, pinned true and pinned false, the
point ORed across the window and ANDed across the winners, forced true and
forced false, taken from the first and from the last lone frame, the lone
distance taken from the first frame, the last, the smallest and the largest,
consulted when the legs already had one and never consulted at all, and the
window's own OR turned into an AND. Fifty-four new checks, most of them asserting
the *property* — that every arrival order of the same frames merges to the same
thing — rather than a case, because the defect was the order dependence itself.

### Six invisible characters deciding whether a road is an offer

The two parsers are held to one corpus, and the corpus is text. Whitespace is
where that stops being enough: **Python's `\s` is Unicode and JavaScript's is
not**, and they disagree about exactly six characters — U+001C to U+001F and
U+0085 collapse in Python only, U+FEFF in JavaScript only.

`normalize()` runs `\s+` in both ports, so a card carrying one of the six
arrives as two different strings and every rule downstream reads a different
card. It reaches a published number, and in both directions. The map screen two
sections down is refused because a payout is never glued to a unit — and with
one space swapped:

| the character between `22` and `min` | the Pi | the browser |
|---|---|---|
| an ordinary space | refuses it | refuses it |
| U+0085, U+001C–U+001F | refuses it | **publishes a $22 offer** |
| U+FEFF | **publishes a $22 offer** | refuses it |

Whichever port collapsed the character does the right thing and the other rates
a road. Same card, same rule, two answers — decided by something with no
appearance at all.

So each port is told about the other's set and both collapse the union. No card
on file carries any of the six, so this is a hole closed rather than a bug
repaired; the corpus now holds all six, which is what keeps it closed. Five
mutations, five caught, including each port reverting to its own language's
idea of a space.

### Does the second order END anywhere near the first?

`stack()` has always answered half the question. It knows what two jobs pay
together and returns an honest RANGE — `worst` where the times simply add,
`best` where the new job rides along inside the old one — because which of those
is true depends on geography it could not see. This is that missing half.

The driver put the requirement precisely: *"close enough so that I don't take two
orders that end up in completely different places"*. Not a distance. A veto.
And: *"the drop off locations will always pretty much be someone's home address
and not the restaurant"*, which turns out to be the rule the parser needed.

**Which end is which.** `find_places` returned an unlabelled list, and on some
cards the last entry is the merchant. A shop is a name the card bracketed —
`Kroger (Merlah Square)`, `GoPuff (Drive)`, `McDonald's® (Moss Green)` — so the
dropoff is the last place that is *not* bracketed. Over 562 cards naming any
place, the last is a bracketed shop on 9, every one a card where only the
merchant read at all, so the honest answer there is nothing rather than a
restaurant. A ride card names the pickup street then the dropoff street, so the
last is still the end; an address split across two entries leaves the tail last,
which is the half carrying the town.

**Where a place is, as coarsely as the card allows.** Two signals, both printed:
the town after the last comma (65% of places) and the compass quadrant these
addresses carry (47%). A town alone is far too coarse — Solvane is 250 of the
960 places on file — and the quadrant is what splits it: the Solvane dropoffs
run NE 50, NW 20, SE 10, SW 5. Together they are about the granularity of *side
of town*, which is what was asked for.

**Deliberately asymmetric**, because the two mistakes cost different amounts. A
wrong "elsewhere" costs a stack that could have been taken. A wrong "near" costs
an hour, a late delivery and a rating. So `near` is said only when the two agree
on everything they both state, and `elsewhere` the moment they disagree on
anything. A shared quadrant with no town is a whole side of the metro and
promises nothing.

Measured against the driver's own stacked pairs — every one correct:

| the two dropoffs | verdict |
|---|---|
| Park Pl, **Solvane** → Cobalt Dr **NW, Solvane** | near |
| Cobalt Dr NW, **Solvane** → E Twin Oaks Dr SE, **Pyrnel** | elsewhere |
| Pochard Ridge Rd, **Telby** → Morvaine Meadows Pkwy NW, **Harrowen** | elsewhere — the twenty-mile pair |
| Rackie St NW, Solvane → *Taco Bell (930 Spring Street)* | nothing said |

It says **what it checked**, not how far apart they are, because how far apart
they are is not something these cards can support. A town and a quadrant that
both agree is `same side of town`; a town alone is `same town`, a weaker claim
reported as one. That distinction was not there at first, and the data insisted
on it: **354 of the agreeing pairs on file are Solvane NE to Solvane NE**, and
northeast Solvane is not a neighbourhood. The word "nearby" was a promise the
cards cannot keep. The driver knows which of their towns are big; the rig should
not pretend to.

Over all 10,007 pairs of offers that appeared within twenty minutes of each
other: **39% elsewhere, 8% same town, 5% same side of town, 48% nothing said.**

That last number started at a worse place. Of the 135 dropoffs the rig could not
put on a map, **112 were not dropoffs at all** — they were shop names the card
had labelled, standing in for somebody's front door. `PLACE_IS_A_SHOP` only
catches a *bracketed* name, and the commonest delivery card prints `@ Pickup
Crumbl` with no bracket and nothing else. So the card's own label decides it
now: a place printed after the word "Pickup" is a pickup however it is named.

The discriminator is the card's layout rather than a list of separators. Between
the label and the shop there is nothing but marks — `@ Pickup |`, `@ Pickup 3)`,
the icon row the crop catches. Between the label and a *later* leg's address
there is always a leg, and a leg is spelled with letters: `at pickup: 1 min
10 mins (4.6 mi) N Vosk Pkwy NW`. So "no letters in between" is the whole rule.

A character window sat beside it and was deleted: on all 604 cards the two
agreed exactly, so the number was a second thing to get wrong rather than a
second guard — and with it gone, every mutation of the rule is caught.

Two smaller reads came with it. A town can follow a full stop, because a street
abbreviation eats the comma (`Tamarack Ct. Dorvan`), and a short run of icon-row
junk can sit between the two (`Hidden Forest Ct, } Harrowen`, `New Hythe Dr, , :
Gorrel Springs`). Fifteen more towns read, none of them false. Together:
unplaceable dropoffs **135 → 25**, and the pairs the rig can call rose from 50%
to 52%.

The 48% that remain are the honest limit — cards where the dropoff carried
neither a town nor a quadrant — and saying so is better than a guess that costs
an hour.

The journal and the CSV export record both ends beside `places`, so a shift can
be replayed through `sameArea` afterwards and the rule argued with on real data
rather than on the four pairs above. That is not decoration: the pairing itself
lives in the web server's memory and never reaches a file, so without the two
ends written down a test shift produces no evidence about this feature at all.

One trap worth writing down. A quadrant has to be a word of its own. 28 of the
places on file contain an ALL-CAPS word — `HOME DEPOT 0156`, `GOODFELLAS PIZZA &
WINGS`, `MIDTOWN` — and **TELLMOOR has an NE inside it**. Without the word
boundary a shouting town donates a compass point it never printed, and two
dropoffs in the same town read as opposite sides of it. Twelve mutations, twelve
caught, and that one needed a test of its own.

#### The same icon, in the other case

The junk allowance in front of the town took a non-letter glyph *or a single
**uppercase** letter*, because the card's icon row lands between the comma and
the town. That is not a rule about towns. It is an accident of which glyph
tesseract picked for the same mark:

    Sedgemont Pkwy & Haysmore Dr, E Harrowen          <- read
    Daffodil Ln & Lilac Springs Dr, j Gorrel Springs  <- silent
    Grant Dr NW & Russell Dr NW, i Tellmoor           <- silent
    Campus Loop Rd NW & Owl Dr, a Tellmoor            <- silent

`area()` returned **null** on 25 of the 1528 places on file — no town, no
verdict, nothing on the stack line — with the town printed perfectly plainly
beside a piece of furniture. `offer_parser.py` has carried a comment about this
exact asymmetry since the address reader was written (it strips the junk with
`CITY_JUNK` on the address path for the same reason); this is the other half of
it, on the path the cards themselves take.

No US town name is preceded by a standalone one-letter word, so nothing real is
skipped, and a whole lower-case *word* is still refused — `Cobalt Dr NW, near
Harrowen` reads no town, because a word there is either part of the name or
evidence this is not an address. On the driver's 210 distinct dropoffs it places
three more and moves **414 pairs off "cannot say" onto an answer** — 382
`elsewhere`, 32 `same-town` — while changing no answer that was already given.

#### The word after the town

`PLACE_TOWN` allows a *second* capitalised word, because towns have them —
Gorrel Springs, Loamy Springs and Vestia Springs are all on this driver's
cards — and it anchors on the END of the string. So one more capitalised word
out of the OCR simply joins the town:

    Vosk Pkwy NW, Ivyhame Page
    Belvan Pl NW, Tellmoor State
    Farmington Dr SW & Holmford Ct SW, Harrowen BORE
    Rd) Riverside Pkwy & Tinmarshe Trl, Vantell Chipotle

**21 of the 73 distinct town readings on file are a real town with a junk word
stuck to it,** and one more is the mirror — `sandy`, where the card said Loamy
Springs. Between them they were turning **96 pairs** of real dropoffs into
`elsewhere` on nothing but OCR damage: a stack refused for a job in the same
town.

Dropping the second word is not the fix. The regex anchors on the end, so
`Loamy Springs` would then read as `springs` and the two readings of it would
stop relating at all. What every one of these has in common is that **one
reading is the other plus or minus a whole word at the end** — and that is the
test. The word boundary is what makes it safe: Harlowe and Harloweville are two
different Georgia towns, 150 miles apart, and this does not join them.

**It only ever withdraws an `elsewhere`; it never manufactures a `near`.** Over
every pair of the 210 distinct dropoffs on file, 96 pairs move from `elsewhere`
to *null* and **nothing else moves** — no new `same-town` is created, and not
one of the 22 town pairs it stops calling `elsewhere` is actually two different
towns. Reporting them as `same-town` instead would have been the easy version
and the wrong one: it stakes the expensive mistake — an hour and a rating — on a
guess about OCR damage, where silence costs a fare and is what this line already
gives on half of real pairs. Getting past the town veto is not the same as
agreeing, so these land in the branch that says nothing, alongside "a quadrant
on its own is a whole side of the metro".

Nine mutations, nine caught — the rule removed, always true, never true, the
word boundary dropped so Harlowe joins Harloweville, the prefix looked for at
the wrong end, the two sides not sorted by length so it only works one way
round, and both ways of promoting "might be one town" into a claim that they
are near.

**Both geography fixes together,** over every pair of the 210 distinct dropoffs
on file:

| | before | after |
|---|---|---|
| cannot say | 12314 | **11996** |
| `elsewhere` | 8913 | 9199 |
| `same-town` | 414 | 446 |
| `same-side` | 304 | 304 |

318 pairs move off silence onto an answer — and the movement *inside*
`elsewhere` matters more than the total: 96 pairs that were being called far
apart on nothing but a junk word now say nothing, and 382 that were saying
nothing now have a town to compare.

### A control that stopped being a control

Once a destination had been read, the **⌖ Dropoff** button's label became the
address it read. The review called this "overflowing across its neighbours in
the bottom bar". Measured, that is wrong — nothing overlaps, the bar does not
scroll and the page still fits. What actually happens is worse in a quieter way.

The bar is a grid of **equal columns** and there are six or seven of them, so on
the rig's own 800x480 panel each button is **122px** wide. A 42-character
address needs **238px**. The driver got `1234 Daffodil L…` — which is neither a
label saying what pressing it does, nor an address they can check.

I was wrong about the remedy first, too: I measured "408px of unused bar" and
thought the button could simply grow. That summed three of the bar's *six*
visible buttons. Six columns of 122px plus five 8px gaps is 772 of 774. **The
bar is full.** There is no width to win.

So the answer is said in **colour** — which this panel already trusts a driver
to read before they read words, and which costs no width at all. The label stays
`⌖ Dropoff`; a `done` class turns it the same green the verdict uses for yes.
The address itself goes where there is room: the button's `title`, and the stack
line's own geography. And it is put on `aria-label` as well, because a colour is
the only thing that changed and a screen reader cannot see one.

One thing this does **not** fix, and it is worth naming: at 480x320 the column
is 69px and `⌖ Dropoff` alone needs 74, so that label is clipped on the small
panel whether or not anything was scanned. That is the bar being over-subscribed
at that size, not this feature, and it is a different piece of work.

### A fix that measured worse than the defect, and was not made

A review found a real structural inconsistency in the merge: `merged['places']`
is rebuilt from the union across frames, but `merged['dropoff']` and
`merged['pickup']` are still whatever the LAST FRAME parsed. That is the defect
shape this project names in its own principles — *a per-frame observation is not
a fact about the card* — and it feeds the order in the car, so it feeds the
stacking geography and the pairing rows.

The obvious fix is one line: recompute `dropoff` from the merged places, the way
`journal.py` already does. **Measured against 238 real multi-frame offers, it
makes things worse.**

| | |
|---|---|
| dropoff unchanged | 200 |
| gained one it currently lacks | 15 — **11 of them merchant scrap** |
| changed to a different one | 23 |

The gains are the tell: `Little Caesars Ss Harre`, `Chili's Grill & Bar (6
items) te ele eee)`, `cls) Ct)`, `Papa John's Store 414 AME ne`. The union of
every frame's places is a bag containing every misreading any frame made, and
`find_dropoff` picks from it by position, not by confidence — so it reaches for
the restaurant when the customer's street was the thing that failed to read.

And two of the 23 changes are outright destructive:

    Cherry St NE, Harrowen               ->  Vella Gir 000%, Renan
    10th St NW & Williams St NW, Solvane ->  Tobbs Xing & Hollard Ct, Ivyhame

A different address, in a different town, presented as where the job ends.

**Voting instead of unioning is worse still.** Take `find_dropoff` of each
frame's own places and keep the majority: 215 unchanged, 4 gained (two of them
scrap) and **14 real destinations lost**, because OCR of a street almost never
agrees byte-for-byte across frames and a strict majority never forms.

So the question became: *does any of this reach the driver?* The stacking advice
reads exactly one thing off a dropoff — `area()`. Over the 124 offers where any
frame named one:

| | |
|---|---|
| every frame agrees on the town | **108** |
| only one frame named a town | 1 |
| no frame named a town | 9 |
| frames **disagree** | **6** |

And five of those six are the junk-word shape `couldBeOneTown` already treats as
one town: `vantell` / `vantell res`, `solvane` / `solvane eater`, `gablemor` /
`gablemor perot`, `harrowen` / `harrowen bore`, `vestia springs` / `vestia`.

**One offer in 124 is a genuine disagreement.** Every fix measured costs an order
of magnitude more than that. So the code is unchanged, and this is written down
so the next person to notice the inconsistency does not spend the afternoon
re-deriving it — the inconsistency is real, and correcting it is not free.

#### Two more of the same shape, measured and left alone

**`uncosted` never reaches the stack line.** `rate()` computes it — a rate with
no mileage deducted, because the distance could not be trusted — and uses it to
withhold green from the verdict panel. It is emitted nowhere, so `stack()` has
never seen it and can paint a pair green off the same rate the panel above it
deliberately would not. Real, and structurally the same mistake as the wire
fields this file already records. (Since superseded on the panel: the stack line
takes no verdict colour at all now, so it can paint nothing green. The state is
still computed and still written into the journal's `pair` rows.)

Measured: **5 of 892 offers are uncosted, and 1 clears the target** — so one
offer in 892 could show amber above and green below. Worth knowing; not worth a
change that has to be got exactly right in the expensive direction.

The reason it is now this rare is worth recording on its own. An earlier note in
this file measured *52 of one shift's 121 offers* as `milesUncertain` and *108
of 202* as uncosted. Over the 892 distinct card texts on file the same parse
gives **3 doubted distances and 5 uncosted rates**. Not a like-for-like
comparison — those were merged readings from single shifts and these are single
frames — and single frames should look *worse*, not better. The leg recovery,
the distance checks and the single-leg clause did that.

**`stack()` divides by stated minutes, not billed minutes.** On a shop-and-
deliver card `rate()` bills extra minutes for the shopping and can return PASS,
while `stack()` divides by the smaller stated figure and can return green for
the same card. The mechanism is real. It needs `secondsPerItem` set and an item
count on the card to bite at all, which is why it has not been seen; it is
recorded here rather than fixed blind, because changing which minutes the
pairing divides by moves every stacked figure on the panel and that is not a
change to make without a shift's data to check it against.

### The offer card still on the phone is not the destination

The destination window opens the instant the button is pressed, and the driver
*then* has to get the address up — so the first reads of almost every window are
of the offer card still sitting there. That was safe only because an offer card
yields no address, which this file asserted in a comment:

> None on every one of the 604 offer cards on file.

**True of that corpus. Over the 900 texts on file now it is five.** A merchant's
branch address carries the same `, ST ZIP` anchor a real address does:

    800 Garrest St NW, Solvane, GA 90818      <- off a Delivery card, twice
    100 Tullmont Ct, Telby, GA 90741
    2603 E, GA 90706                          <- and two fragments
    Vantell, GA 90706

Any one of them ends the window with the wrong answer *and stops it looking* —
the first address found wins. The order in the car is then recorded as ending
where it started, the stack line compares the next offer against a restaurant,
and the pairing written to the journal calls it `scanned: true`: a full address,
confidently wrong, which is the expensive direction.

**A measured claim in a comment goes stale as the corpus grows, and this one was
load-bearing.** The destination scan trusted it and had no guard of its own.

The guard is the payout. *A screen with a payout on it is an offer, not a
destination* — grammar, not a phrase list, and it costs nothing because a
navigation screen has no payout to lose. All five of those cards carry one, so
it closes the path completely. The comment in both ports now says what the data
says.

My own first attempt at this overstated it: synthetic cards like `Dollar General
(925 Merlah Rd Nw, Tellmoor, GA 90744)` made it look like *every* delivery card
leaked its merchant address. Real ones print `Dollar General (925 Merlah Rd Nw)`
with no state and no ZIP, so the anchor never fires. Measuring turned "this
happens constantly" into "this happens 5 times in 900" — still worth closing,
but not the thing the synthetic test claimed.

### A shift driven to test the stacking advice was a test of nothing

The offers reach the journal. The marks reach the journal. **The advice did
not.** The stack line was computed in the web server's memory, painted once, and
lost — so after a shift the file held what every card said and which ones the
driver took, and nothing whatever about what the panel had told them.

Which makes the only question worth asking unanswerable: *when it said take
both, was it right?*

That is not a gap in the analysis, it is a gap in the experiment. A shift driven
to test this feature produced no evidence about it.

So a pairing is now written down at the moment it is made — one row per offer,
`kind: 'pair'`, alongside the marks and the rules:

```
held   pay, minutes, dropoff, SCANNED, heldMs
offer  pay, minutes, dropoff, pickup
stack  pay, worst, best, minMinutes, maxMinutes, state, sure, ends
```

Everything a person needs to grade one decision without having been there: both
ends, both payouts, the range the panel drew, the colour it drew it in, and the
geography verdict. `held.scanned` is the other half — whether that destination
came off the card or off the **⌖ Dropoff** scan, which is the difference that
button exists to make and the thing most worth measuring.

**The colour is no longer drawn, so `stack.state` is no longer what the panel
said.** It came off because it painted "take both" green under a PASS headline
45 times in the real week, off money the held job had already earned. It is
still written, so the row keeps its shape, and every row from then on carries
two more fields: `stackShown: false`, and `said`, the headline's verdict off the
card's own offer line (null from a scanner that does not send one). The offers
page reads `said` for "Called it", the tally and the dot on those rows, and
`stack.state` only on rows without `stackShown`, which were written while the
colour was on the glass. The journal is append-only; without the stamp the two
kinds of row could not be told apart.

**A null stack is recorded as null rather than skipped.** "How often can it say
anything at all" is the question this feature lives or dies by, and a file that
only contains the times it spoke would answer it wrong.

Written **once per offer**, where an offer goes on the record — not in
`withStack()`, which runs five times a second for as long as the card is on the
phone. Best-effort: a journal that cannot be written must never stop the panel
answering. The advice is the product; this is the notebook.

**And the sync had to learn it, or the whole thing was pointless.** A pairing
has an id and no `seq`, which is exactly the shape `syncKey` rejects — the same
failure its own comment already records for marks, where "a shift's worth of
tags went nowhere, silently, under a malformed count nobody looks at". Without a
`pair` branch every one would have been dropped on the way to the box at home,
which is the only machine where a shift gets analysed. Reverting that branch
fails four checks; reverting the recorder fails the pairing outright.

### The stack line said two things and could show neither

The line that answers "can I take both?" had **no browser check at all**, which
is how it shipped as one `nowrap`, ellipsised string with the map link appended
as a child element. Measured on the rig's own panel:

| | 800x480 | 480x320 |
|---|---|---|
| text wanted / box | 784px / 750px | 754px / 434px |
| `⤳ route` box, relative to its parent | 34px outside | **235px outside** |
| `elementFromPoint` at the link's centre | the link | **nothing** |
| `#places` height, for a 15px font | **9px** | **0px** |

Three separate failures, one cause each.

**Both of the things this line alone can say were at the END of the string,** so
both were the first thing the ellipsis ate. `ENDS ELSEWHERE` went first, leaving
amber — and amber then also meant "the range straddles your target". The driver
was shown one colour standing for two different claims, with the words that tell
them apart cut off. That is the claim that costs an hour when it is missed.
(The row has since lost its verdict colours, so amber on it now means ENDS
ELSEWHERE alone; the words still have to survive the ellipsis.)

**An inline-block child of an `overflow: hidden` box is laid out past the edge,
not wrapped.** So the link — the one thing on this panel a driver is meant to
press — had its box entirely outside the parent on the small panel, where
`elementFromPoint` at its centre found nothing at all. It could not be pressed.

**And a flex item with `overflow: hidden` has no automatic minimum size.** Both
the address and the stack line have it, to ellipsise — so in the verdict column
both were shrinkable to *nothing* while the 125px rate block beside them kept
every pixel. The address of the job, on the one screen a driver looks at while
deciding, drew nine pixels tall for a fifteen-pixel font.

It is now a flex row with the priority stated: the arithmetic shrinks and
ellipsises, because the same figures are on the panel above it; the geography
and the link never shrink, because nothing else says them. The geography became
a **chip** rather than more words in the same run — the complaint was that one
colour meant two things, and a shape the arithmetic cannot take is readable at a
glance in a way another shade is not. And the one-line facts are `flex: none`,
because there is no such thing as most of a line.

Ten checks on the glass, at both panels, measuring what a driver can actually
see and reach: the row unclipped, the arithmetic actually giving way (or the
rest proves nothing), the chip and the link inside their box and
`elementFromPoint`-reachable, and the address at a full line. Reverting the
layout fails ten of them; reverting the `flex: none` fails two more at 0px.

### Two ways the rig could go quiet and never come back

Both in `startScanner()`, both found by an adversarial review of the lifecycle,
and both cost a whole shift rather than one offer.

**The retry that was never scheduled.** When a process runs out of file
descriptors there are none left to build pipes from, so `spawn` returns a child
whose `stdout` and `stderr` are undefined. The guard for that writes
*"Retrying."* and returns — and it returned **before** the `'close'` handler
that schedules the retry was attached. So nothing retried. `scanner.proc` stayed
set, `/api/status` kept answering `running: true`, the panel kept its green dot,
and the rig read nothing for the rest of the shift with "Retrying." in the log
and nothing retrying.

The comment sitting above it said the close handler *"only ever needed the
chance to run"*. The code returned past it. A comment describing a fix the
control flow skips is worse than no comment: it is why nobody looked again.

Handlers now go on immediately after the spawn, before any guard can return.
Checked structurally — the ordering, asserted on the source — and labelled as
structural, because nothing a test can do to this server makes `spawn` hand back
a child with no pipes. The choice was that check or none, and this failure is
too expensive to leave unwatched.

**The order in the car, thrown away by a restart.** `startScanner()` cleared
`scanner.holding` and `scanner.offer` on every start. The watchdog kills a
scanner blocked in the camera driver roughly every minute it stays blocked — so
a wedge mid-delivery took the order with it: the stack line went silent for the
rest of that delivery, and Drop and the destination scan vanished off the panel
with a job still in the car. That is the one time the pairing advice is worth
anything.

The distinction the code was missing: `started`, `error` and `heardAt` are facts
about the **process**, and a new process makes them false. The order in the car
is a fact about the **driver's car**, established by their own press of "Took".
A camera that crashed says nothing about whether there is food on the back seat.
Both already end on their own terms — `holding()` expires an order on the card's
stated time, and the offer is served with an age the panel judges for itself —
so neither needs a restart to end it, and a restart is the wrong reason. They
are set up once, where the object is built, and `startScanner()` does not mention
them.

Driven for real: the watchdog suite marks an offer taken, lets the scanner wedge,
and checks the order is still there after the replacement starts. The fake
scanner emits that offer on its FIRST start only, so "the order survived" cannot
be confused with "the replacement said it again". Reverting the fix fails all
three.

### The leg that lost its minutes, and took its distance with it

`legs_short_a_distance` catches a leg that lost its miles. This is its mirror,
and the more dangerous half: **minutes are the denominator**, so a leg dropped
for having none makes the journey shorter in time *and* in miles, and the rate
looks bigger twice over.

Five of the 604 cards, from two causes, and four of the five turn a PASS into an
ACCEPT:

| what the card printed | what happened | the frame alone | the eight frames voted |
|---|---|---|---|
| `$9.05 ★5.00 min (44 mi)` | the star rating sits where the duration goes; `00` reads as zero minutes | **$49.62/hr ACCEPT** | $19.86/hr PASS |
| `$8.07 ★490 ll min (35 mi)` | the minutes spelled entirely in stand-ins | **$35.40/hr ACCEPT** | $15.89/hr PASS |
| `$12.04 … 1 min ll mins (5.4 mi)` | the same | **$40.24/hr ACCEPT** | $19.48/hr PASS |
| `$11.02 ★5.00 min (5.2 mi)` | the rating again | **$59.82/hr ACCEPT** | $45.87/hr ACCEPT |

Both refusals are *right*. `HAS_DIGIT` is correct to refuse `ll min` — "stacked
guesses are how noise becomes data" — and `5.00` is a rating, not a duration.
What was wrong is that **the leg's distance went with them**.

The rule needs no phrase list, because the card already says it: a bracketed
distance belongs to the time printed beside it, which is exactly what `LEG`'s
trailing group encodes. So a bracketed distance sitting outside every leg is a
leg the reader failed on. Zero false positives across the 604 — not on a shop
card's `(6 units)`, not on the distance-first card whose leg keeps its own
distance, not on the `+14 min (+ 2.0 mi)` shape.

And the answer is not to guess the missing time. It is to stop calling the
reading whole: the rig keeps looking, the panel says it has not finished, and a
later frame supplies the leg — which is what already rescued three of these five
at scan time. Five cards go from `whole` to unfinished and nothing else moves.

The flag is **ANDed** across the merge window, unlike everything else in
`accumulate.py`, which ORs. The others ask "did any frame see this?"; this one
asks "has any frame managed to read the whole journey yet?", and one that did is
the answer. Fed the damaged frame twice and the good one once, in any order, the
merge publishes 7.0 miles over 22 minutes and $18.95/hr — the truth — instead of
2.6 miles over 10 minutes and $49.62.

Thirteen mutations, thirteen caught, including a straight revert and both halves
of the merge rule.

### Two screens, one card, two answers

Found by pointing five adversaries at work that had already shipped, with one
instruction: break it. All five landed something.

**The browser doubted a reading it had already repaired.** `rate()` reaches a
verdict with `miles` — the distance after its own recovery pass — and then asks
`doubt()` whether to stand behind it. The Python passed `miles`. The JavaScript
passed `parsed.miles`, the number *before* the repair. On a delivery card with
19 minutes left on the deadline:

    $8.25 Guaranteed (incl. tip)  24 mi  Deliver by 6:05 PM

both ports publish 2.4 miles, charge $0.72 of mileage on 2.4, and print
$23.78/hr — and then the Pi says CLOSE CALL while the browser withholds the
verdict entirely, because 24 miles over 19 minutes is 75.8 mph. Not the cautious
port; the incoherent one. `d4cb918` changed the Python line and touched the
JavaScript file in the same commit without making the matching change, and the
shared corpus missed it by a hair: its fixture for that card sits at 25 minutes,
where the original speed is under `doubt()`'s limit, and asserts miles and cost
but never `state`. It does now.

**A guard failing in both directions at once.** The real-digit rule two sections
up was applied to the lone distance as well, and there it has no backstop:
refusing the token leaves the card with *no* distance, so no mileage is charged,
the rate goes UP, and the verdict is capped. `l.S mi + 25 min` on a $12.50 offer
published **$30.00/hr CLOSE CALL** where the truth is 1.5 miles and a **$28.92/hr
ACCEPT** — a real green light clipped, and the number it was clipped to inflated.
A `1` lost to an `l` or an `I` is this OCR's commonest single confusion.

The amendment is the shape of the thing rather than a longer list: the badges the
rule was written against are bare — `Smi`, `Lmi`, `Imi`, `4, Smi ~ fast charger`
— while a real distance on this card prints a decimal point. A token that kept
its point kept its structure, so it is read; a bare one is still refused. Zero of
the 604 cards change either way; this closes a hole rather than fixing an
observed error.

**And a correction to the section below.** Its first version said this driver's
fastest real offer runs at 43 mph. That was the fastest of one shift's *green*
offers, not of all of them. The fastest confirmed offer on file is 41.4 miles in
47 minutes — 52.9 mph — so `MAX_MPH` at 55 has about two miles an hour of
headroom, not twelve.

The attack that produced that correction also argued the recovery should not fire
between 55 and 75 mph at all. It was tried, and the corpus refused it: `$7.09
34 min (36 mi) total` is a real card at 63.5 mph whose distance really is 3.6
miles, and three long-standing fixtures rest on it. Every *confirmed* real offer
on file sits at or below 52.9 mph, and the one row above the line — 115.6 miles
in 123 minutes — had already been marked uncertain by the rig itself. So
recovery in that band is right for this rig on the evidence available, and the
change was reverted rather than shipped. The exposure is real and stated here
rather than closed: a genuine offer above 55 mph whose distance printed no
decimal would be cut to a tenth of itself.

### One card, filed as five offers

A journal row is an offer the rig finished with. Two rows carrying the same
payout and the same duration a few seconds apart are not two offers a driver was
shown; they are one card whose window closed and re-opened while it was still on
screen. **90 cards in this driver's journal were filed more than once — 104
surplus rows, 7.6% of it**, every one of them counted again in every median on
the offers page, and eleven disagreeing with themselves about the distance. One
`$12.99` card off Dave's Hot Chicken appears three times inside 35 seconds, and
the first copy says 17 miles where the other two say 7.7.

Two mechanisms, and they turned out to be the same root cause as everything else
in this section.

**The leg had nothing to be recognised by.** `accumulate.py` matches a reading
to a leg slot on *either* its time or its distance agreeing — deliberately, and
the reasoning is in `_slot_for`: each field fails differently and neither is
reliable alone. But on the distance-first card the leg carried no distance, so
only exact equality of minutes was left. One frame reading `28 min` as `26 min`
lined up with nothing, `_is_a_different_card` called it a replacement, and the
window reset. Teaching `LEG` the distance-first shape gives the slot its second
signal back.

**The window was a stopwatch, not a silence.** It was measured from the *first*
reading — `now - self.started` — so it expired while the driver was still
looking at the card. The module's own `QUIET` constant already had the right
idea one screen up: *"readings of one card arrive in a burst; a gap means the
burst ended."* A burst is bounded by silence. It now closes after twelve seconds
of nothing.

Measured on one card fed to the real accumulator:

| | today | with both |
|---|---|---|
| 16 frames over 45s, minutes wobbling twice | **5 offers** | **1** |
| 40 frames over 2 minutes, clean | **8 offers** | **1** |
| a different card, same payout, 10 minutes later | 2 | 2 |
| a replacement card, same payout, immediately | 2 | 2 |

The distance is voted on now too, because it rides on the leg: a delivery card
read as 7.9, 7.9, 1.9, 7.9 and 79 miles published the wrong number in 48 of 120
arrival orders and now publishes 7.9 in all 120.

The two that must still separate, still separate — and neither relies on the
clock. A different payout keys differently; a replacement paying the same to the
cent is caught by `_is_a_different_card`, which outranks the window and was
written for exactly that case.

The `LEG` change is a group renumber in both ports, which is the real hazard:
Python's unmatched groups are `None` and JavaScript's are `undefined`, and a
port that misses one index is a silent wrong number rather than a crash. Both
ports agree on all 741 texts on file, every field. **121 of the 604 cards get an
honest leg, and not one published number moves** — no pay, no miles, no minutes,
no flag, no verdict. The distance was always being found; it just was not part
of the leg it belonged to.

Fifteen mutations, fifteen caught, including a straight revert of each half.

### The distance check that ran before the distance arrived

Five lines of code motion, and the largest correctness change in this file's
history by the number of readings it rescues.

`check_distance` sat above the `LONE_MILES` branch. On every card whose distance
the *legs* do not carry — which is the delivery card this driver is mostly shown,
`8.0 mi + 25 min`, where the `25 min` half is a minutes-only leg and the distance
arrives a few lines below — the check ran while `miles` was still `None`,
returned immediately, and the distance was then set **after the last thing that
could have looked at it**. And then stamped `milesChecked: True`, whose own
comment claimed the check had already run against the legs' own minutes. It had
not. That flag also gates `rate()`'s second attempt at recovery, so the false
stamp shut the other door too.

**140 of the 604 cards on file take that path.** Five of them are damaged, and
were being published at 98, 117, 157, 196 and 2220 mph — three at a *negative*
dollars per hour, because the phantom distance ate the whole fare as mileage
cost:

| what the card printed | before | after |
|---|---|---|
| `+21 min (+55 mi) total` — a real Applebee's run | 157 mph, −$26.89/hr, refused | 5.5 mi, **$15.54/hr** |
| `+23 min (+75 mi) total` | 196 mph, −$40.25/hr, refused | 7.5 mi, **$12.57/hr** |
| `+18 min (+35 mi) total` | 117 mph, −$14.93/hr, refused | 3.5 mi, **$16.57/hr** |
| `+8 min (+13 mi) total` | 98 mph, $4.50/hr, refused | 1.3 mi, **$30.83/hr — an ACCEPT** |
| `74mi+-thr2min` | 2220 mph, cost $22.20 charged | distrusted, uncosted, still refused |

And the class, not just the instances. Strip the decimal from the distance of
every card that takes the lone path and ask what each version does:

| | repaired | refused outright | silently wrong |
|---|---|---|---|
| before | 0 | 115 | 13 |
| after | **119** | 0 | 9 |

A lost decimal on the driver's dominant card format meant *no verdict at all*,
115 times over. It now means the right number, 119 times.

**It is code motion and nothing else.** `check_distance` never returns `None`,
so the `miles is None` test in the branch above is unchanged by moving the call
below it, and every card whose distance came from a leg gets the identical
answer. Measured twice: all 604 cards clean, zero differences; and again with the
decimal stripped from all 462 leg-borne texts, zero differences. Twelve
mutations, twelve caught.

**What it costs, stated plainly.** It extends the divide-by-ten recovery to the
lone-distance path, and that is the optimistic direction — the one this project
cares about most. A genuine long haul whose decimal the camera lost is now
silently shortened: `$45.00 ... 60 mi + 55 min` is 60 miles and $29.45/hr today
and becomes 6 miles and $47.13/hr, with $16.20 of real mileage cost gone. Three
things bound it, and none is a proof. The card prints the decimal on 131 of the
140 lone-path cards, and `60.0 mi` is refused. `MAX_MPH` is 55; this driver's fastest
*confirmed* offer runs 41.4 miles in 47 minutes — 52.9 mph — so the headroom is
about two miles an hour, not the twelve an earlier version of this section
claimed. (The 43 mph figure quoted there was the fastest of the shift's *green*
offers, not of all of them.) One journal row does sit above the line, 115.6
miles in 123 minutes at 56.4 mph, and the rig had already marked its distance
uncertain.
And zero of the 604 cards land in the 55–75 mph band where a lost decimal is
neither recovered nor doubted. It is the same exposure `recover_decimal` has
always carried on the time-first format, where it fired 36 times and was right
every time.

**Why the fixtures came with it.** All 27 lone-path texts already in the corpus
sit far below `MAX_MPH`, so every one of the 573 checks passed identically with
and without the motion — the suite could not have caught a revert. Six new cases
pin it: the real Applebee's card, the same delivery card damaged and undamaged, a
believable whole-number distance that must *not* be divided, one too far gone to
divide that must be doubted rather than charged, and a distance that printed its
decimal being believed at 60 mph.

**What it does not fix,** because the same audit measured these and they stay
open: a lone distance that reads too *small* is still unguarded in both
versions, since `check_distance` only ever divides. The other two are done —
`legs_short_a_distance` firing zero times on all 604 cards is fixed four
sections up, and the third one on this list — the accumulator
not voting on a lone distance, so the $15.60 GoPuff card published 1.9 miles in
two of six arrival orders — is fixed three sections up, along with the two flags
that decide what may be done to the number it publishes.

### The ACCEPT that was a road

The rig photographs whatever is on the phone, and between jobs that is the map.
One screen off this driver's own shift, read as an offer:

    The Townes at Morvaine ... Windsor Drive ...
    3min   8   11 min   $ 22min   &   Ti min   3 min (1.0 mi)
    Fastest route now due to traffic conditions   Saves gas   Add stops   Share

Route alternatives, with a map glyph in front of one of them that read as a
dollar sign. `find_pay` took **$22**, the four durations summed to 39 minutes,
and the panel showed a green **ACCEPT at $33.38/hr — for a road**. It went into
the journal as an offer and into the medians as a rate. Its door-to-door speed
was 2 mph, against a median of 17 for the shift's real offers.

No list of screens, and no attempt to decide what an offer "looks like": that
road was found by asking what the *payout* is, and a payout is never glued to a
unit. A card says what its money is — `Guaranteed`, `Includes expected tip` — or
says nothing, and the ride cards say nothing at all: 231 of the 604 print no such
word, so a rule keyed on the label would have thrown away a third of the shift.

The narrow version is the shipped one. Only the abbreviations these screens
print — `min`, `mins`, `mi` — and not the spelled-out forms `LEG` tolerates,
because a merchant is exactly what sits beside a payout when the label between
them does not read, and `$12 Minute Maid Park` would otherwise lose its payout.
`Mi Casa` is the collision that remains, and it fails in the safe direction: no
payout, so no verdict, rather than a wrong one.

The test of whether it is narrow enough is a real card off the same shift:

    $13.05  *% 493  © Verified   $ 12 min (6.3 mi)   Tolls Ferry Rd NW, Solvane

A stray glyph in front of the leg, on an offer the driver actually took. The $12
is refused and the $13.05 headline is untouched. One card in 604 changes — the
map stops being an offer and becomes an unfinished reading, which is what it is.
Eleven mutations, eleven caught.

**43 of the shift's 49 green lights survive a re-read and a speed check.** The
six that do not are the two priority chips, the two `$ Bound Ct` phantoms, this
road, and one card where a star rating ate a journey leg. The driver took none
of them.

### A street name that read as an eighty-dollar offer

`DC` is the parser's list of characters OCR swaps for digits — `O` for 0, `S`
for 5, `B` for 8. It exists so a number that lost one character to the lens is
still read as the number it is, and that is right. What it did not say is that a
token made ENTIRELY of those stand-ins is not a number missing a character. It
is a word.

Off a real card, two lines under the headline:

    $9.03 Guaranteed (incl. tip)  30 min (10.8 mi) total
    Doro's Italian Restaurant (Ivyhame)   $ Bound Ct & Shoals

`B` reads as 8, `o` reads as 0, and **"$ Bound" became an $80.00 payout**. The
largest dollar figure wins, so a $9.03 delivery was published at **$153.52/hr,
ACCEPT** — the highest-rated green of that shift. The dollar sign was real. Every
digit after it was a guess.

The rule was already in the file, one function away, in these words: *"the number
in front of it has to contain a real digit. 'SI min' is two guesses stacked, and
stacked guesses are how noise becomes data."* Durations had it. Money never did.

It now applies to the payout, to **both halves** of a rejoined split headline —
`$S 8.75 Guaranteed` would otherwise glue a guessed `S` to a confirmed `8.75` and
invent $58.75 — and to a lone distance, where `4, Smi ~ fast charger` off a real
card reads as five miles.

Two cards in 604 change, both from the phantom $80 to their true $9.03 and from
ACCEPT to PASS. No corpus text moves. Ten mutations, ten caught — and one of
them, "the split rule checks only the cents half", survived the first pass and is
the reason the `$S 8.75` case exists.

**Not applied to a leg's distance,** and the reason is worth keeping. Refusing
`(SO mi)` leaves the leg with a time and no distance, and on a single leg the
card labelled `total` that reading calls itself *whole*: no distance means no
mileage charged, so `$12.45 20 min (SO mi) total` goes from $32.85/hr with a
distance to **$37.35/hr without one**, unflagged, and into the medians. Today the
same token becomes 50 miles, which `check_distance` catches as 150 mph and pulls
back. A guard that turns a caught error into a silent one is not a guard. The
honest fix is for a leg that lost its distance to stop the reading being whole,
which `legs_short_a_distance` does for two legs and cannot do for one — and that
belongs with that work.

### One payout, read as two numbers, filed as two offers

The headline is the biggest type on the card, and the crop's own edge runs
through it. The space between the dollars and the cents comes back wider than it
is, and `$18.75` arrives as `$1 8.75`. `find_pay` reads the largest dollar
figure it can see, which is **$1**.

Nine of the 309 cards on file, four distinct offers:

| what the card said | what the panel said | verdict shown | verdict owed |
|---|---|---|---|
| $25.60, 36 min, 8.3 mi | $2 | PASS, −$0.82/hr | **ACCEPT, $38.52/hr** |
| $18.75, 39 min, 18.0 mi | $1 | PASS, −$6.77/hr | PASS, $20.54/hr |
| $15.60, 37 min, 7.9 mi | $1 | PASS, −$2.22/hr | **CLOSE CALL, $21.45/hr** |
| $10.40, 40 min, 12.1 mi | $1 | PASS, −$3.95/hr | PASS, $10.16/hr |

The first row is a real green light the driver never saw. But the worse fault is
the one in the middle column: **some frames of the same card read the headline
whole and some split it**, and the accumulator keys a card by its payout. One
physical offer files as two, and the panel alternates between two verdicts while
the driver is looking at it — one card in the export flickers between $28.85/hr
and $1.54/hr five times in seventeen seconds.

The halves are only put back together where **the card's own label follows** —
`Guaranteed`, `Includes expected tip`. That is the whole safety of it, and the
direction of the danger decides the design: a fabricated payout is a *larger*
number, and a larger number is a green light. Gluing on digits alone would read
`$8 5.00`, where the 5.00 is a star rating, as an eighty-five dollar offer.

Two things the rule refuses, both from the same reasoning:

- **Only a plain space may sit between the halves**, because that space *is* the
  defect — one number printed with too wide a gap. Anything else between them
  means they are two things. Let the gap hold four characters of slack and 60 of
  the 420 texts on file change what they match.
- **A chip split the same way is still a chip.** `+$5 0.00 included` over a real
  $13.08 headline is the same fifty-dollar lie as `+$050 included` two sections
  up, so `PAY_CHIP` had to learn the split form too — otherwise the rule that
  rejoins numbers hands the chip straight back as the payout. That was a real
  defect in the first draft of this, caught by mutation rather than by a card.

Fourteen mutations, twelve caught. The two survivors are equivalent, and
provably rather than by inspection: allowing the gap to be empty only ever
re-reads a number `MONEY_STRICT` already read to the same value, and widening
the dollars half past three digits can only produce five integer digits, which
is above the sane bound in every case.

Across the 309: nine cards recover their payout, **no card's payout changes that
was already right**, and none of the 140 texts in the shared corpus matches at
all.

### The ACCEPT that was made of a missing deduction

202 offers off one real shift, and the arithmetic behind every verdict in it:

| | offers | median $/hr | ACCEPT |
|---|---|---|---|
| a running cost was charged | 94 | $12.03 | **2** |
| none was charged | 108 | ~$23 | **33** |

The target is $25. So **53% of the shift was rated with no running cost at
all**, and that is where all but two of the ACCEPTs came from. Twenty of the
thirty-five fall below the target once the distance printed on the card is
charged — a floor, not an estimate, because on those rows the distance itself
is partial.

The mechanism was one line, and the flag feeding it was right. When a leg loses
its miles, `legs_short_a_distance` marks the reading, and its docstring names
the danger exactly: the error "errs optimistic, which is the one direction that
turns a pass into an accept." Then `rate()` answered that flag by charging *no*
mileage at all — optimistic again, by a second route. The comment on it said
falling back to gross "overstates the rate slightly". On this shift that
overstatement ran to a **median of 30%, a p90 of 173% and a maximum of 334%**.

`target` is a net line. A rate with no cost off it is a **ceiling** on the
offer, not the offer, so it cannot be compared to that line. The verdict is now
capped at CLOSE CALL rather than the number being withheld: the driver still
sees the rate, the addresses and the arithmetic, and decides. What they no
longer get is a green light the arithmetic cannot support. Replayed over the
same 202 offers, ACCEPT goes from 35 to 2, thirty become CLOSE CALL, three stop
getting a verdict at all, and **nothing that was a PASS moves**.

**What it still cannot do.** The cap stops an upper bound earning an ACCEPT; it
cannot stop it reading a band high. $16.05 over 34 minutes and 33.7 miles is
$10.48/hr costed and $28.32/hr uncosted — a clear pass showing as a close call,
and no cap fixes that while the number is still on screen, because that number
is all the rig knows. `test_money.py` asserts the guarantee that holds and
counts the residual rather than hiding it. Shrinking it means charging the
*partial* distance instead of none: where a leg's miles are missing the sum is
an under-estimate, so charging it tightens the bound rather than inventing
anything. That is a change to the cost model, and it is the next one to make.

### A distance nobody could check

A delivery card states a distance with no time beside it. `check_distance` needs
a denominator to work — losing the decimal in "3.6 mi" is caught because it turns
a 6 mph errand into a 63 mph one — so with no minutes it returned the number
untouched, unflagged, and a lost decimal went straight into the running cost.

**2.4 mi read as 24 mi is charged $7.20 of mileage instead of $0.72.** $18.1/hr
becomes $2.5/hr, with nothing on any screen saying the distance was doubted. A
ride card never had this hole, because its legs carry their own minutes.

The machinery was always there and unreachable. `check_distance(25, 24.0,
had_decimal=False)` already returns 2.4 and says it corrected it — it just needs
a denominator, and for a delivery card that is the time left until its deadline,
which is worked out in `rate()` because it needs the clock. So the re-check
happens there, and `rate()` now returns the distance it actually judged with, the
way it already returns the minutes it judged with and for exactly the same
reason. The journal and the panel take it from there, so a row cannot record 24
miles beside a rate worked out over 2.4.

Two guards make it safe, and each was found by a check failing rather than by
foresight.

**A printed decimal is not "recovered" away.** The fact is lost the moment the
string becomes a float — "10.0 mi" and "10 mi" arrive identical — so the token's
own punctuation is carried through `parse()`. Tested where it decides the
answer: 60.0 miles with 25 minutes to run is 144 mph, so the recovery *would*
fire and make it 6.0, and the printed point is the only thing stopping it. The
first version of that fixture used 10.0 mi at an ordinary speed, where
`check_distance` never reaches the recovery at all and the guard was doing no
work — the mutation walked straight through it.

**An absent flag means leave it alone.** `milesChecked` says the parser had
nothing to check the distance against. A caller building the reading by hand —
the keypad, a test, an old row being re-rated — has no such key, and reading its
absence as "not checked" let `rate()` recover a decimal from a distance that had
already been checked, or typed: a hand-entered **115 miles over 63 minutes came
back as 11.5**, and the speed doubt that should have fired never did. It is an
explicit `is False` now, and `test_money.py` pins it.

### A guard a shorter trip walks under

`SANE_RATE_OVER_MINUTES` was written as a boundary and implemented as two
branches, which made it a **step**. Below ten minutes nothing applied but
`SANE_PAY`'s own $300 ceiling, so:

| | verdict |
|---|---|
| $136 over **10** minutes | doubt, $810/hr |
| $136 over **9** minutes | **ACCEPT, $899/hr** |

$300 over three minutes was a green ACCEPT at $6000/hr. A guard a shorter trip
walks under is not a guard.

It is one expression now — `pay / (max(minutes, SANE_RATE_OVER_MINUTES) / 60)` —
so the ceiling never loosens as the duration shrinks. Below the boundary that is
a flat cap on the **pay**: $33.33, the payout that reaches `SANE_RATE` at ten
minutes. It refuses none of the 568 real offers on record — the largest under
ten minutes is $5.00 — and no corpus card that was not already wrong.

**And it caught something the investigation said no bound could.** One verifier
concluded the fix was orthogonal to the failure OCR actually produces and that
the honest change was presentation instead. A challenger refuted that with a
card sitting in this project's own corpus: `$47.53 9 min (3.1 mi) trip 53L min
(18.6 mi) away`. The second leg reads as rubbish and is correctly dropped, which
leaves the nine-minute pickup leg carrying the whole payout — parsed complete,
`is_whole` False, and rated **ACCEPT at $310.67/hr where the truth over 62
minutes is $46**. The continuous ceiling catches it. A lost leg makes pay,
minutes and miles each individually plausible; it is the rate they imply
together that cannot be true.

Both were right about different things. Some lost legs clear the cap and are
caught; the one the pictures produced — $16.05 over 4 minutes, $241/hr — sits
below the $300/hr the corpus pins as an ordinary short hop, and no ceiling can
have both. That one belongs to `whole`, below.

### The panel in the car did not hedge

`live.html` computes `settled = r.locked && r.whole !== false` and appends a
"?" to the verdict when a reading is a fragment. `render_panel` — the OpenCV
panel actually bolted to the dashboard — never saw `whole` at all, so the same
reading the web page qualified showed in the car as a flat green ACCEPT. The
loop already had the value: it computes `whole` and hands it to the resample
burst, to `emit`, to the voice and to the journal. The panel was the one
consumer left out.

It arrives as an argument rather than being recomputed, because `is_whole` has a
deadline branch — a delivery card is legitimately whole with no legs at all, and
a panel restating the test from the legs would qualify every delivery card the
rig reads. It defaults to `True`, so a caller that does not know cannot cast
doubt on a reading that never earned it.

The same pass found `DOUBT_LABELS` had no entry for `rate`, the reason added
with the ceiling above — so a card the other two screens named as CHECK PAY AND
TIME fell back to READ AGAIN on the one screen where the driver cannot go and
look it up.

*And the check written to stop that happening again could not see the two
reasons that were forgotten next.* It derived the list from
`inspect.getsource(doubt)`, which finds four of the six: `leg` and `screen` are
decided in `rate()`, not in `doubt()`, and are assigned rather than returned. So
the panel had no name for `leg` for as long as `leg` existed, under a sentence
here saying the next reason could not be forgotten. Both parser ports now carry
`DOUBT_REASONS`, `rpi/test_lint.py` holds that list against what `doubt()` and
`rate()` can actually produce, and it asks each of the **seven** surfaces that
turn a reason into words — the panel, the rig's voice, the driving screen and
its voice, the phone scanner, the keypad and the keypad's refusal toast — to
cover every reason it can be given and none it cannot. Every one of them was
missing a different entry when that check was written.

### The second look that could not happen

`_look` takes a second OCR pass in a different page-segmentation mode when the
first found no payout. It was gated on the reading having minutes — and a
delivery card never has any. Over **591 rendered delivery reads it fired zero
times**, against 10% of ride reads and 13% of shop reads: dead code for one of
the three card shapes the rig supports. Widened, it fires on 3.7% of delivery
reads and recovered the payout on 8 of them, every one correct, with no wrong
read introduced.

Two details decided it, and neither was in the original proposal.

**`is not None`, not truthiness.** `deliverBy` is minutes since midnight, so a
card saying "Deliver by 12:00 AM" carries **0** — falsey. The truthiness test
would have left the block dead through the one hour it is most likely to be
read, on a rig whose recorded shift ran to half past two in the morning.

**The agreement check had to be tightened in the same commit.** Its job is that
a second opinion which also rewrites the journey is a different reading, not a
recovered payout. On a ride card it pins the two numbers the rate is made of. On
a delivery card `minutes` is None on *both* sides — degenerate on 591 of 591
reads — so `miles` alone was carrying it, and on 2 of the 22 firings miles was
None on both sides too: **nothing at all anchoring the swap**. Meanwhile the
deadline, which is what `rate()` divides the payout by on this card shape, was
the one field left free to move. A retry shifting 7:15 PM to 9:15 PM turns
$49.79/hr into $13.80/hr; to 6:45 PM, into a confident $143/hr. Widening the
gate without closing that is the one ordering that makes the rig worse.

Both are named functions now — `worth_a_second_look` and `second_look_agrees` —
rather than expressions inside a method that needs a camera frame to reach. The
first version of their tests re-implemented the gate beside the assertions, so
the only thing tying test to code was a string search for the source line: a
mutation to the gate could fail the grep but never the behaviour. A check that
cannot fail on behaviour is not checking behaviour.

### $816 an hour, on a card that said $1.36

Five readings that shift reached the panel as ACCEPT at between $103 and $816
an hour. `doubt()` checks the payout against a sane range, the duration against
a sane range, and the two together against a sane speed — and **nothing checked
the pay against the time**. $136 is inside `SANE_PAY`, ten minutes is inside
`SANE_MINUTES`, and $816/hr is a decimal point that did not survive the read.
The same card read correctly elsewhere in the file says $1.36.

The first version of the check was a flat rate ceiling, and the corpus refused
it — correctly. **$/hr is unbounded as the duration shrinks**: $10 for a
two-minute half-mile hop is $300/hr and is an ordinary offer, which the corpus
has held since long before this. A ceiling that clips a real offer is the same
failure as one that lets a misread through, pointed the other way. So the
ceiling applies only above ten minutes, where a rate describes the card rather
than a tip dominating it: over $33 for ten minutes, $100 for thirty, $200 for
an hour. None of which these apps pay.

It is its own reason, `rate`, rather than a variant of `pay`, because the pay
may be right and the time wrong — and "check the payout" would send a driver to
the wrong half of the card. The panel says **CHECK PAY AND TIME** and withholds
the rate.

### A rate with no running cost taken off it

`rate()` charges no mileage at all for a distance it does not trust, which is
the right call — costing a journey on a number that was misread invents the
correction as well as the distance. The consequence is that such a row's `$/hr`
is a gross figure, and on a rig with a cost per mile it sits in the list a few
dollars above where it belongs.

Nothing the scanner writes today lands there. Every route to `milesUncertain`
also trips `suspect` or `whole === false`, both already excluded from every
figure, and `test_journal.py` asserts that as a property rather than trusting
the coincidence. This is about the rows already on disk.

Until 19 August the two thresholds were different numbers reached by different
reasoning in different parts of `offer_parser.py`: a distance was distrusted
above `MAX_MPH`, 55, and a reading called suspect above `SANE_MPH`, 75. Every
journey computing between the two — a real highway run, or a misread landing in
that band — was written distrusted, **not** suspect, and whole. Those rows are
indistinguishable from clean ones to every test that came after, and each of
them pulls the median, both quartiles and the recommended line upwards.

`Advice.trustworthy` excludes them now, guarded on the row's own
`costPerMile`: at zero nothing was ever deducted from anything, so a cost-free
rate is not out of step with its neighbours and dropping it there would be
throwing away a perfectly good offer for a difference that does not exist. The
offers page explains such a row rather than listing it silently.

### Three sentences on the offers page that were not true

**Two percentages of two different totals, side by side.** The headline read
"At $25/hr, 52% of 48 offers cleared the line — though only about 38% were
yours to take". The first figure is over every usable offer in the range. The
second is `Advice.replay`'s, over only the offers that fall inside a run of
scanning, because `runs()` drops the rest — on the sample above, 13 of the 48.
A reader subtracts them, and gets a number about nothing. Both are counts now,
each printed next to the total it is out of, and the replay gets its own
sentence rather than hanging off the first with a "though", which is what made
it read as a correction to the figure before it. `replay()` returns `seen`
alongside `takes` so the denominator can be stated rather than implied.

**A gross total in a page of net ones.** "You marked 6 as taken, worth $342.10
at a typical $34/hr" summed the payouts. The `$34/hr` beside it is after
running costs, the note at the foot of the page says "Rates are after $0.35/mi
of running costs", and every other figure on the page obeys that. Now this one
does too — and only claims to when something was actually subtracted, since
with costs set to zero the two totals are the same number.

**"No rate could be worked out from this reading" — printed under a rate.**
A row is set aside if it is hidden, suspect, or not whole. The explanation had
a branch for each of those but hidden, so a row the driver had hidden
themselves fell through to the generic last line, two lines under its own
perfectly good `$/hr`. It is the one row on that page whose absence from the
figures is explained by something the driver remembers doing, and it was the
one given no explanation.

While there: a chart of one bar is not a comparison. "Rides and shop orders"
drawn over a single row labelled "Not stated" tells the reader nothing, twice.
That section and the time-of-day one now go when there is nothing to compare,
instead of leaving a heading over an empty box that reads as a chart which
failed to draw.

### Three files, and where they live

The browser asked the camera side for three things, and each was a file:
`.viewing` (somebody is watching, and which of the two views they want),
`.recalibrate` (forget where you think the phone is — gone with ⟳ Re-find),
`.cropbox.json` (read this box, drawn by hand). rpi/handoff.py lists the ones
there are now. Files rather than a socket or a signal, because the
scanner is sometimes a child of the web server and sometimes a systemd unit
that has never heard of it.

They lived in `rpi/`, on the card. Everything about them says they should not:
each exists for seconds, none should survive a reboot, and once `.viewing`
started carrying which view the driver wants, the web side began rewriting it
about once a second for as long as a browser was fetching frames. The live
frame moved to `/dev/shm` for exactly this reason and these were left behind.
They are there now — `uberscan-viewing`, `uberscan-cropbox.json` and the
later ones — with the aiming picture and the OCR staging images.

**Found by a rule, not by a list.** The live frame can afford to be sloppy
about this: `framePath` in `server.js` takes whichever candidate is freshest,
which is right either way because one side writes it and the other reads it.
These are handshakes. A request written where the reader is not looking is not
a stale picture — it is a button that does nothing and never says so. So both
sides answer the same question the same way (is `/dev/shm` a directory this
process may write in?) and get the same answer, because they run as the same
user: the unit's `User=` is the account that installed it, and otherwise the
scanner is the server's own child. `rpi/handoff.py` holds the Python version,
`server.js` the JavaScript one, and `rpi/test_handoff.py` runs both and
compares the answers character for character.

The readers still look in the old place too, and clear both. Upgrading is a
`git pull` that moves both sides at once, but the scanner is a long-running
process and the web server is restarted far more often, so on one machine the
two really can be minutes apart — and a request left lying in the other
location would be adopted whenever the scanner next restarted, moving the crop
or throwing away a good calibration hours after it was asked for.

The aiming picture came along too. `autopilot.py` wrote it to `rpi/` while the
scanner it hands over to wrote to RAM, so the web side had two candidates to
choose between by mtime when it should only ever have had one — and the picture
a driver aims the mount by was a different file from the one they watch offers
on.

### Getting them off the car

#### A copy that cannot be read is not an empty copy

The far end de-duplicates by building a set of what it already holds, which is
what makes an upload idempotent and is the reason a timer can run it every ten
minutes. Those rows came from a reader that answered `[]` to **every** error —
including a journal that is there and cannot be read. An empty set makes every
incoming row look new.

Reproduced against the real server, running as a user that could append to the
journal but not read it, which is the one shape that reaches this (every error
that also breaks the append is already refused loudly):

```
GET  /api/journal/newest  ->  {"ok":true,"newest":0,"have":0,"offers":0}
POST /api/journal/ingest  ->  {"ok":true,"added":20,...}      x3
lines on disk (started 20): 80
```

Sixty duplicate rows, `ok: true`, and a `have` that is wrong. And `newest: 0`
disables the repair as well: the rig computes no shortfall, falls through to a
thirty-day floor, and re-sends a month of offers every ten minutes for as long
as the fault lasts — with both ends reporting success the whole time. The only
backup quietly filling with copies is the exact failure the sync design lists
first among the ones it must not have.

`ENOENT` is still "nothing recorded yet". Anything else now says so:

* **ingest** refuses with 500 rather than appending what it cannot de-duplicate.
* **newest** still answers `200`, and still says what the build `can` do — a rig
  told nothing about a reachable machine goes on to blame it for being out of
  date — but it reports `readable: false` and offers no number at all, because
  the number is what triggers the thirty-day re-send.
* **the rig** declines to send, on stderr rather than through `say()`, and exits
  non-zero. `--quiet` is for the routine chatter of a ten-minute timer; this is
  a standing fault at the other end, and it is the one the install gate has to
  catch, since a backup that cannot merge is not a backup.
* **the offers page** still renders, but says `The journal could not be read` —
  an empty history and an unreadable one look identical otherwise, and only one
  of them is worth acting on.


The journal is the only thing this rig produces that cannot be made again. The
scanner can be reflashed in an afternoon; a year of what the work actually paid
cannot. Until there is a second copy it lives on one SD card, in a vehicle,
which is the least durable place in the system.

So `rpi/sync.py` pushes it to a machine that stays at home. That machine runs
**this same server** with the camera side switched off:

```sh
# on the machine keeping the copy
SCANNER=0 JOURNAL=/var/lib/uberscan/journal.jsonl npm start
```

`JOURNAL` wants to point *outside* the checkout — left at the default the copy
lands in `rpi/journal.jsonl` inside the clone, which works but stands your only
backup next to a `git clean`. The server creates the directory itself when it
is allowed to, so a path under your home directory needs nothing done to it.
Somewhere like `/var/lib` it is not allowed to, and then it prints this and
tells you to run it:

```sh
sudo mkdir -p /var/lib/uberscan && sudo chown $USER /var/lib/uberscan
```

**It keeps serving either way**, so a running server is not by itself evidence
that the journal has anywhere to go. That is deliberate — the pages and the
verdict are worth more than the write — but it means the line is worth reading
for. It is the last thing printed at startup, after the addresses.
`config-backup.json` lands beside the journal.

`SCANNER=0` is not optional on that machine. Without it the server tries to
start the camera scanner, fails on the missing picamera2, and restart-loops
every few seconds forever — harmless to the ingest endpoint but a spinning child
process and a log full of nothing.

`SCANNER=0` is already a supported mode — it exists so the site keeps working
when the camera does not — and it gives the offers page, the JSON API and the
CSV export with no camera, no picamera2 and no OCR.

**Install it as a service, though, and not as a command in a terminal.** That
line above was for a long time described here as "the whole install", and it
ends the moment the machine reboots, the terminal closes or an unattended
upgrade restarts something. Nothing tells the driver: `far_end()` returns None
on a refused connection and `sync.py` exits 0, deliberately, because a car is
offline most of the time and a timer that complains every ten minutes about a
normal condition is a timer nobody reads. So a backup that has simply stopped
looks exactly like a car that is out of range, and the only copy of the one
artefact that cannot be regenerated is back to being one SD card in a vehicle.

```sh
# on the machine keeping the copy
sudo COPY=/var/lib/uberscan/journal.jsonl bash rpi/install-service.sh
```

The same script as the rig's, which is the point: the two ends run the same
server and the unit differs in three lines — `SCANNER=0`, `JOURNAL`, and the
audio and video groups the copy machine has no use for. Two unit files would
drift. It also makes the directory and gives it to you, which is the step the
box above tells you to do by hand, because the installer is already root and
that is the one moment in the install where it is free.

```sh
# on the rig
cd ~/Uber_Scan && git pull
bash tools/install-sync.sh http://nuc.lan:8080
```

That works out where the checkout is, which account owns it, and where python3
lives, rather than assuming any of them — **and it runs the sync once before
installing anything.** If that fails it stops and says why, because a timer that
has never succeeded once is a timer that fails quietly forever.

The first version of this shipped ready-made unit files with `User=pi` and
`/home/pi/Uber_Scan` written into them. That is the default on a fresh Raspberry
Pi OS image and wrong the moment anyone names their account something else — and
it fails at `systemctl enable` with a message about a missing unit file, which
points nowhere near the actual problem.

```sh
systemctl list-timers uberscan-sync.timer    # when it next runs
sudo systemctl start uberscan-sync.service   # run it now
journalctl -u uberscan-sync.service -n 20    # what it said
```

**The rig does the reaching, both ways.** A car is behind cellular NAT and
cannot be reached from outside, so the direction is not a preference. It also
means the sync works the same on the driveway and on the motorway rather than
only when parked — *if* you give it an address that works from the road. A
Tailscale or WireGuard name does; a `192.168.x.x` one only syncs when the car
is at home, which is the one time the data was never really at risk.

The same run also asks the copy for what *you* did there — a tick or a hide
made on its offers page, an offer typed on its keypad — and hands those to the
rig's own server, so both journals end up saying the same thing about the same
offer whichever machine you said it on. That needs the rig's server address,
which is `http://127.0.0.1:8080` unless you moved it: pass `--local` or set
`SYNC_LOCAL` to match `PORT`. If the rig's server is not answering, the run
says so on stderr and still exits 0 — the offers still went. `--no-pull` is the
old, one-way behaviour.

**It is idempotent, and that is the entire design.** Every row can say what makes
it itself, and the far end appends only what it has never seen — so the same
batch can arrive twice, or ten times, and nothing duplicates. There is no stored
offset to drift out of step, no resume logic, and no state on the rig beyond the
journal itself. A connection dropped half way through costs nothing: the next run
sends the same rows again and they land. The sender is allowed to be crude
because the receiver cannot be fooled.

A reading of an offer is identified by its `id` and `seq` — a better read of a
card already seen is the same id at a higher seq. **The rows you make by hand are
not shaped like that**, and for a while they did not cross at all: a mark ("I
took this one") has an id but no seq, and a rule ("stop showing me my own test
card") has neither, because on the machine that writes them there is one journal
and nothing to de-duplicate against. Every tag was refused and counted under a
`malformed` total nobody reads, while the offers around them went across and the
copy looked complete. A note is now identified by when it was written and what it
said — both fixed when it lands on disk, neither ever rewritten — so tags already
sitting in a journal cross over on the next run without anything being changed.

A row of a `kind` the receiving build has never heard of is carried across rather
than dropped, as long as it can say which row it is. The copy is meant to outlive
the build that filled it.

Each run asks what the far end already has and sends from an hour before that.
The overlap is deliberate — two machines do not share a clock, and a row can be
written while a request is in flight. Re-sending an hour costs a few kilobytes;
missing a row loses an offer permanently.

**Being out of range is not a fault.** A car is offline most of the time, so a
failed connection prints one line and exits 0. A timer that reports a problem
every ten minutes for a normal condition is a timer nobody reads. A *refusal* —
a token that does not match, a body over the cap — exits non-zero, because
retrying will not fix it.

There is no authentication by default, on the assumption that the machine
keeping the copy is somewhere only you can reach — a LAN, or behind a VPN. If
that stops being true, set `SYNC_TOKEN` on the far end and pass `--token` from
the rig, and the ingest endpoint starts requiring it. Unset, it costs one
comparison. Note that this is the only part of the project that accepts writes
from off the machine; everything else is a read.

`config.json` goes across too, into `config-backup.json` beside the journal —
400 bytes holding the corners, the lens, the flicker-safe exposure and your own
target and running costs. None of it is irreplaceable the way the offers are;
every number can be measured again. But re-aiming a camera and re-deriving an
exposure at the roadside is an afternoon, and it is small enough that there is
no reason to make anyone spend one. It is written only when it changes, and
something that is not a calibration is refused rather than stored — a backup
that cannot be restored is worse than none, because it is believed.
`--no-config` turns it off.

### On a mobile hotspot

A 2GB-a-month plan is plenty for the rig itself and can be gone in an hour if
anyone watches the camera from home.

| what | about | from |
|---|---|---|
| the journal reaching the NucBox | 25MB a month | 5.7MB a week (`journal.WEEK_BYTES`), only new rows, every 10 minutes |
| the sync asking where the copy is up to | 5–10MB | six small requests an hour while the rig is on |
| Tailscale keeping its tunnel up | 10–50MB | not measured here; it varies with how often the connection changes |
| clock, address lookups | under 5MB | tiny requests |
| `map.html` asking where the car is | at most 0.72MB an hour, only while it is open | `/api/status` every 10 seconds while the page is on screen, for the "you are here" dot: 1,783 to 1,996 bytes an answer, measured on the rig's own snapped status.json files with the dot's fields added. Free on the Pi's own screen; a cost only when the page is open from elsewhere |
| map tiles | not measured | OpenStreetMap's tiles, fetched by the browser for the panel's Map view and for `map.html`, only while a map is on screen. The view never follows the car — it is fitted once on the way in — so a map left alone fetches nothing more, and every pan or zoom fetches more. What a shift of Map view costs has never been measured, so nothing in this table counts it |

**Watching the live camera over the VPN is what spends it.** The scene view is
a 480px JPEG at quality 60, about 20KB (measured on the test frame), and while
somebody watches it is sent at up to 30 a second (`SNAPSHOT_FAST`): about 600KB
a second, roughly 2GB an hour. The panel on the rig's own screen costs nothing
— that is the Pi talking to itself — and so does the phone when it is on the
same hotspot as the rig, because Tailscale finds the direct path. Reading the
offers page or the panel's numbers from home is a few kilobytes a refresh.
The panel's stream carries a heartbeat every four seconds, and the GPS fix on
it is 121 of each beat's bytes as the server relays it (240 without, 361 with)
— 108,900 bytes an hour while a panel is open from somewhere else.

Two more things that can spend a month's plan in one go: an `apt upgrade` (do
it at home on Wi-Fi), and putting the phone itself on the hotspot — the driver
apps and navigation are a full-time driver's gigabytes, not the rig's.

## Tuning

```sh
python3 rpi/bench.py --image some-frame.png
```

Sweeps warp heights, crops and read sizes on your hardware and prints where
reading breaks. Take the smallest warp height that still reads and leave margin.
The `read size` rows show what scaling the card up before OCR costs and buys;
`as-is` is the old behaviour, and it is worth seeing the difference on your own
frames rather than taking the table above on trust.

**What each kind of read costs on the rig**, with no frame of your own:

```sh
python3 tools/pi_bench.py          # on the Pi, from the repo; under 3 min
python3 tools/pi_bench.py --n 3    # fewer reads of each
```

It draws its own screens (rpi/testcards.py: invented cards, no camera, no
owner's data) and times, five reads each, the six reads the rig makes: an
Uber card through the centred box; DoorDash's stops card through a box drawn
round an Uber card, rescued by the finder and its evened-out second read,
and again with the finder's sheet refused and the box raised; that card's
next read through the crop the rescue taught; the Trip Planner read across
the whole screen as ⌖ reads it; and DoorDash's map label. Each with the spare
threads on and off, as median and p90 in ms with how many gave the card's own
answer, and the CPU's temperature and throttle flags before and after. Safe
with the scanner running — it opens no camera, writes nothing and runs at
nice 10 — but then it shares the cores, and its last line says the service
was up; stop it (`sudo systemctl stop uberscan`) for the rig's own figures.
A time budget (`--budget`, 150 s of reads by default) ends each cell early
on a slow or hot Pi, and `n` says how many were taken. `--json` for a file.

**What the rig's other work costs a read**, the same screens with the rest of
the scanner running beside them:

```sh
sudo systemctl stop uberscan
python3 tools/pi_bench.py --busy        # three runs of 40 s, ~2.5 min
```

Paired reads taken back to back by the scanner's own `Reader`, an Uber card
then DoorDash's stops card (a new offer each, so its first read is rescued),
with `MapLabels` asked after every DoorDash read (its label given as a store
so it is never found: every 2 s, the worst case), `MapBands` once an offer,
and a stand-in camera loop every 33 ms (the real motion gate, the live view
by the real `write_snapshot`) whose every tick is timed. Three runs: the
reads `alone`, then busy with the engines' gate off and on (`--slots`). Each
says the Uber and DoorDash reads' median and p90 with how many gave the
card's own answer, the loop's tick (median, p95, max, ticks a frame late),
the health line's `time:` stages, and the gate's engines at once and waits.
`--view screen` composes the phone view (15/s off the sensor frame) instead,
`--no-label`, `--no-band`, `--no-spare`, `--no-pair` leave each out. Not
niced, unlike the table — the stand-in is the camera loop — so stop the
service first. Writes nothing in the repository (a temporary folder for the
live view and the bands, removed after).

**What lite's read crop saves before the engine sees anything**:

```sh
python3 tools/pi_bench.py --copy        # a second or two
```

The read's sensor copy and its warp to the read height, off the whole
2328x1748 frame and off the window lite copies instead (`PL.read_window`: the
screen's box, a 16 px margin, edges on multiples of 32), median of `--n`.
The copy here is out of an ordinary array where the rig's is out of the
camera's mapped buffer, so on the Pi it says which way and roughly how far.
On the development box: 12.2 MB in 1.0 ms against 3.4 MB in 0.3 ms, the warp
2.7 against 2.3 ms.

If reads fail in the car but the preview looked fine, the usual causes are, in
order: glare across the card, exposure too short (raise `--exposure`; below
~10000µs OLED dimming shows as dark bands), and focus (`--lens`, in dioptres —
4.0 is 25cm, 3.0 is 33cm).

## One offer, several looks

A single frame is not always a complete read. Glare across one line or a blink
of defocus can cost a leg, and a card listing a pickup *and* a trip then reports
only the half that survived — which reads as a shorter, better-paying job than
it is. On a real card that difference was $25.90/hr against $20.51/hr: at a $25
target, accept versus pass.

So readings of the same offer are merged over a short window. The pay is the
key — a different payout is a different offer, and the window resets rather than
lending one card's distance to another. A leg is matched to one already seen
when *either* its duration or its distance agrees, so re-reading the same leg
does not add it twice and a misread field lands in the slot it belongs to; only
a genuinely different leg extends the total.

Where two readings of one leg disagree, the more frequent wins, and a tie takes
the **larger** value. Two arguments, and they agree: OCR drops a digit far more
often than it adds one, so of two equally popular readings the larger is the one
that was not corrupted; and more minutes is a lower `$/hr` while more miles is
more running cost, so the larger reading is the one that understates the offer.
(This used to take the *smaller* value, on the stated grounds that a shorter
time makes an offer look worse. It does the opposite — `$/hr` is pay over time —
and one frame reading `23 min` as `3 min` tied one-all and won, reporting a
$20.51/hr pass as $93.38/hr, the strongest accept of the shift.)

Everything that moves money is decided this way and not by whichever frame
arrived last: the minutes, each leg's distance, a distance no leg claimed, the
item count and the deadline. The two flags that decide what may be *done* to the
distance — whether a duration stood beside it, and whether the card printed a
decimal point — are rebuilt from the merge too, and the decimal point travels
with the reading that won the vote rather than across the window.

Addresses are the exception: they are kept rather than voted on, because an
address is not arithmetic and the failure that matters is not seeing one at all.

This needs more than one look, and the motion gate only fires once per card
because a card sitting still is not a change. After anything with a payout is
read, the scanner therefore keeps sampling for a few seconds. Reads report
`legs` and `mergedFrom` so a merged answer is visible as one.

## Correctness

All of it, in one command:

```sh
npm test                # all 47 suites
npm run test:quick      # ...minus the two that run tesseract
```

That command did not exist for a long time. `npm test` ran the three JavaScript
suites and the Python ones could be run only by knowing to loop over
`rpi/test_*.py`, so the eight hundred checks covering the camera, the reader,
the tracker and the money were in practice run by whoever remembered them.
`tools/test.sh` runs the lot, prints a line each, and exits non-zero if any of
them fails.

It runs the suites that only wait — on a server, a browser, a scanner's clock —
several at once, as many as the machine has cores, after the twelve that need
the machine to themselves (the OCR suites, the ones with a budget on wall time,
and the two that read the whole tree) have run alone. On a four-core machine
that took the gate from 55 minutes to 22. `TEST_JOBS=1 bash tools/test.sh` is
one suite at a time, as it always was; `TEST_JOBS=N` sets how many at once.

The Pi parser is a port of the browser one, and both run the same corpus:

```sh
node tests/corpus.test.js       # 1523 checks, the shared corpus
node tests/parser.test.js       # 112 on the browser side alone
node tests/advice.test.js       # 450 on what line to tell a driver to draw
node tests/crop.test.js         #  22 on the trip from a drag to a crop box
node tests/measure.test.js      #  64 on the measurement that decides how this
                                #     rig should learn geography — held hardest
                                #     to the rule that a table may not be
                                #     scored on rows it was built from
node tests/placesreport.test.js # 369 on the NucBox's offline report of where
                                #     good offers start: a pin only where one
                                #     place answers inside the card's disc, no
                                #     colour on a no-effect fixture or on an
                                #     hour passed off as a place, the floor,
                                #     the unplaced share and its pay gap, the
                                #     wait after a drop, and no dropoff on the page;
                                #     takes and real $/hr per place, card vs
                                #     real, the waits join, strand risk, parked
                                #     spells with held time cut out, the app
                                #     split, add-on share, gone quiet, the
                                #     weekly trend's floor, $/mi, and the
                                #     nightly script's swap and failed run;
                                #     the Strategy tab one computation with
                                #     tools/strategy.js, its takes timed by
                                #     the report's own rule, an order's miles
                                #     its record's odometer or the GPS log,
                                #     and no approximate point moving a figure;
                                #     card vs paid, the server's earnings read
                                #     and drawn under the actuals; where
                                #     the car waited by its own fix, ranked
                                #     the same way, a refused fix no place,
                                #     and the drop to the next Took
node tests/trends.test.js       # 125 on the offers page's Trends tab: an offer
                                #     counted once however often it was read,
                                #     the corrected pay and no suspect or
                                #     "pay unread" row in a median, the 4am day,
                                #     the hours and weekdays, the grid's shade
                                #     and floor set together, a rate card that
                                #     recovers the prices it was built from,
                                #     the ruler and percentile intervals,
                                #     earned per hour gross and net, the wait
                                #     for a good offer, off against quiet, the
                                #     timeline across Monday 4am and 1 Nov,
                                #     B against A with no difference unshaded,
                                #     /api/trends uncapped and refused in lite
node tests/ddmiles.test.js      #  98 on tools/measure_dd_miles.js, where
                                #     DoorDash's miles start: the rules fixed
                                #     before the run (two confirmed violations
                                #     B, one C, an unconfirmed one no vote, a
                                #     card read held in neither set, too few
                                #     telling rows C, A only with
                                #     the odometer agreeing, shapes that
                                #     disagree C), and no place in its output
node tests/reportcheck.test.js  #  14 on tools/report_check.js, the reports
                                #     checked against the real journal on the
                                #     NucBox: aggregates only — every invented
                                #     id, text, place, coordinate and pay
                                #     looked for in what it prints, and none
node tests/strategy.test.js     #  90 on what $/hr to expect and what holding
                                #     out for a line paid: the curve's answer
                                #     worked by hand, a thin tail never the
                                #     best, free time with every hold cut out,
                                #     a card read twice counted once, a clock
                                #     step never a delivery, and the held-out
                                #     check of a line per block; card against
                                #     what the app paid by app, restaurant and
                                #     block, a pending tip left out
node tests/earnings.test.js     # 220 on what the app paid and which order it
                                #     was: Uber's earnings screen as tesseract
                                #     reads it (tests/fixtures/earnings.json),
                                #     one trip however often it is uploaded, a
                                #     tip settling and never un-settling, a
                                #     clear match, a chain's two orders left to
                                #     the driver, the rig off, the app's clock
                                #     off the rig's, one order per trip
node tests/sw.test.js           #  13 on the offline worker in Chromium, with
                                #     no signal and with a rig slower than it
                                #     waits: live.html?route opens as the
                                #     panel, a page never cached is the honest
                                #     notice, a script's query still exact,
                                #     and a reload after a deploy is the new
                                #     live.html, never the cached one
node tests/buildstamp.test.js   #  41 on the panels after an update: the
                                #     server's build on /api/status, read off
                                #     the checkout without git; build-watch.js
                                #     once per build per tab, never a loop;
                                #     live.html and lite's card in Chromium
                                #     over real restarts, loading themselves
                                #     once when idle, never under a card
python3 rpi/test_earnings.py    #  17 on the same screen drawn at the phone's
                                #     size and read by the real tesseract, as
                                #     the server runs it: PNG, JPEG, the time on
                                #     either line, a scroll past the top
python3 rpi/test_parser.py      # 1603 — the same corpus, plus the Pi's own
python3 rpi/test_twin_parity.py # 27212 on both parsers' WHOLE answers being
                                #     the same: every corpus text and 1,500
                                #     fixed-seed misreads of them, parse(),
                                #     rate() and the screen readers, not only
                                #     the keys a case names
python3 rpi/test_accumulate.py  # 322 on merging readings across frames, on a
                                #     recovered leg staying recovered, and on
                                #     one address read twice staying one place
python3 rpi/test_pipeline.py    # 426 on where to look, how big, what to log,
                                #     the two pictures the live view sends, and
                                #     lite's window of the sensor read the same
python3 rpi/test_cardfind.py    #  85 on finding a card taller than the card
                                #     box from its button up, and on every
                                #     reason it gives for not being sure
python3 rpi/test_exposure.py    # 192 on flicker, brightness, gain and
                                #     exposure, on both ends of running out,
                                #     and on an empty mount in the sun never
                                #     being reported as a phone
python3 rpi/test_track.py       # 137 on following the phone as it drifts, and
                                #     on the centre recovery that never fired
python3 rpi/test_profile_threads.py # 12 on the look `kill -USR2` asks
                                #     for: each thread's processor time by
                                #     name, a wait said as waiting, one look
                                #     at a time, nothing before it is asked
python3 rpi/test_gps.py         # 194 on the position stamped beside a card:
                                #     that a fix too old to mean anything is
                                #     refused rather than rounded, and that a
                                #     row written before the rig had a GPS
                                #     still reads
python3 rpi/test_journal.py     # 410 on keeping one row per offer, on a
                                #     distrusted distance always saying so twice,
                                #     and on the row agreeing with the screen
                                #     about why a verdict was withheld
python3 rpi/test_repeats.py     #  77 on one card read many times
python3 rpi/test_calibrate.py   #  75 on what calibration may overwrite,
                                #     which frame it is allowed to write from,
                                #     and the focus that frame was taken at
python3 rpi/test_cropbox.py     #  42 on a box drawn by hand
python3 rpi/test_money.py       # 255 from a picture of a card to a $/hour,
                                #     and on a rate with no running cost off
                                #     it never earning an ACCEPT
python3 rpi/test_scan_pi.py     # 883 on the loop that holds the camera, on
                                #     which live view it is being asked for,
                                #     and on one card being named once however
                                #     many times it is read
python3 rpi/test_sync.py        # 204 on getting the offers off the car, and
                                #     on a far end that cannot read its own copy
python3 rpi/test_scanjs.py      # 209 on the phone's own scanner, through a
                                #     real browser (skipped without Playwright)
python3 rpi/test_liveview.py    # 111 on the picture the driver watches, on
                                #     nothing else being served with it, on the
                                #     dashboard layout being wired up, on which
                                #     of the two views was asked for, on the
                                #     offer a reopened tab can still mark, and
                                #     on one shift's figures being counted the
                                #     way the offers page counts them
python3 rpi/test_watchdog.py    #  22 on a scanner that runs without working
python3 rpi/test_autopilot.py   #  47 on the one command that takes the rig
                                #     from nothing to scanning, and on the
                                #     branch that used to brick it
python3 rpi/test_keypad.py      # 111 on the fallback input path, driven
                                #     through a real browser one key at a time
python3 rpi/test_lint.py        # 522 on the faults that only surface when a
                                #     cold branch runs, and on nothing the rig
                                #     writes being committable (flake8 optional)
python3 rpi/test_handoff.py     #   76 on the three files the browser and the
                                #     camera pass requests through, and on both
                                #     sides finding them in the same place
python3 rpi/test_service.py     #  58 on the systemd units BOTH installers
                                #     write, asking systemd itself whether an
                                #     environment assignment survived
python3 rpi/test_lite.py        # 1350 on the lite edition (lite/README.md): every
                                #     door its switch shuts, checked shut with it
                                #     and open without; no NucBox question asked;
                                #     the verdict still arriving; and its card
                                #     fitting 800x480, 1024x600, 480x320 and a
                                #     phone in both themes (skipped without
                                #     Playwright)
python3 rpi/test_card_words.py  # 490 on lite's card words in both copies:
                                #     card-words.js with lite.html's own script
                                #     under node and rpi/card_words.py, over one
                                #     corpus (tests/fixtures/card-words.json),
                                #     each held to its answers and the two to
                                #     each other, with planted drifts caught
                                #     (the page's half skipped without node)
python3 rpi/test_lite_screen.py # 372 on lite's card with no browser: the
                                #     stream and its replay's age, every corpus
                                #     card drawn and measured at 480x320 and
                                #     320x240, the framebuffer's bytes at 16, 24
                                #     and 32 bits, STARTING first, NOT CONNECTED
                                #     on a drop, the stale tick, black on a stop
python3 rpi/test_camera.py      #  42 on which tuning file opens the camera, and
                                #     on who is already holding it
python3 rpi/test_doctor.py      # 138 on the preflight running to the end, on
                                #     slower not being reported as broken, and
                                #     on a journal with a hole in it being
                                #     reported at one line and failed at more
python3 rpi/test_tesseract.py   # 125 on the kept OCR engine reading exactly as
                                #     the spawned binary did, and on every way
                                #     it can fail ending with the rig reading
python3 rpi/test_dashboard.py   # 1396 on what the driving screen shows while a
                                #     card is being read, after, once the card
                                #     has gone and only the driver knows they
                                #     took it, and on the shift figures saying
                                #     words rather than a number whenever one
                                #     would be wrong (skipped without
                                #     Playwright)
python3 rpi/test_layout.py      # 4336 on every page fitting the screen it is
                                #     bolted to and being readable from the
                                #     driving seat (skipped without Playwright)
python3 rpi/test_offerspage.py  # 556 on the offers page as a driver reads it:
                                #     the search, the undo, the runs and the
                                #     empty states (skipped without Playwright)
python3 rpi/test_stacking.py    # 172 on judging a second job against the one
                                #     already in the car
python3 rpi/test_server.py      # 1111 on the server's own edges: two readers of
                                #     the journal at once, a mark for an offer
                                #     it has forgotten, a scanner re-reading
                                #     the same card, a journal directory that
                                #     is not one — and on the CSV export, which
                                #     is the one thing here that leaves the
                                #     machine and had no check at all
python3 rpi/test_map.py         # 231 on the map check page: that it asks
                                #     nobody anything until told to, that it
                                #     keeps to one geocoder request a second,
                                #     that it shows what it could not place —
                                #     including the pins that landed in
                                #     another state — and that the positions
                                #     the rig's own GPS recorded are drawn
                                #     only when asked for
node tests/assemble.test.js     # 486 on where the order in the car ends: one
                                #     hold decided as before, and a Trip Planner
                                #     filed from pages stitched only on the cues
                                #     the screen gives; and on whether an
                                #     offer's pickup is the store of an order
                                #     in the car, by its door or, distinctive
                                #     and close by, its name
node tests/mapview.test.js      # 638 on the deciding behind both maps, with
                                #     no map: the geometry, the cache, and the
                                #     one-request-a-second rule against a fake
                                #     clock, which is what makes the awkward
                                #     cases — two walks in a row, a cache hit
                                #     mid-walk, a hotspot that drops — cost
                                #     milliseconds instead of seconds
node tests/pagebar.test.js      # 23 on the parked pages' shared bar: the
                                #     one order and names, and every way
                                #     that leads nowhere somewhere marked so
                                #     it can be taken off there
node tests/foodareas.test.js    # 111 on the restaurant map: invented places
                                #     through the real exporter, the
                                #     clustering into commercial areas, the
                                #     pickup matched by its nearest place,
                                #     chainOf, and /api/food (unset, broken,
                                #     lite, and the rig's relay of it)
node tests/streets.test.js      # 106 on the NucBox's street index, from a
                                #     handful of invented streets through the
                                #     real exporter (osmium-tool when it is
                                #     installed) and the real server: names
                                #     matched as Uber prints them and as OCR
                                #     misreads them without one street becoming
                                #     another, corners at a shared node and at a
                                #     bridge, a dual carriageway as one corner,
                                #     and a stretch cut at the box's edge
python3 rpi/test_loop.py        # 551 on the scan loop re-telling a card once
                                #     the rest of it arrives, going quiet when
                                #     a read never returns, saying so when a
                                #     button press is refused, and lite's read
                                #     crop giving the full rig's offers
python3 tools/test_autoupdate.py    # 177 on the update on a real git: a shift,
                                    #     a dirty tree, a diverged branch, the
                                    #     lock and a dependency change each a
                                    #     skip, and a shift begun in the fetch;
                                    #     the rig's hours and its one update a
                                    #     driver day, across the 4am turn; a bad
                                    #     build rolled back to the exact commit,
                                    #     in the run after a power cut too; and
                                    #     the nightly's
                                    #     diagnostics never failing the night
python3 tools/test_gpslog_tidy.py   #  45 on tidying the GPS logs unattended
python3 tools/test_shift_report.py  # 267 on what each order really took and
                                    #     what the shift adds up to: a gap in
                                    #     the GPS log never a stop and never
                                    #     miles, a parked receiver's wander
                                    #     never miles, and no place printed;
                                    #     --strategy's answer worked by hand,
                                    #     only a reliable order timed; the
                                    #     records CSV's paid columns off the
                                    #     newest earning row of each trip;
                                    #     a pickup's wait from the stop
                                    #     pattern, never the door's
```

If the two parsers ever disagree, that suite fails. Edit one, re-run both.

One class of disagreement the corpus could not see, until it was given cases
that reach it. **Python's `\d` and `\b` are Unicode-aware and JavaScript's are
not** — `٢٠` is a number to one and not to the other, and an accented letter
ends a word for one and not the other. On
`$16.05 3 min (1.1 mi) away ٢٠ min (7.3 mi) trip` the Pi read both legs and
reported 23 minutes at $41.87/hr; the browser matched only the first and
reported 3 minutes at **$321/hr**. Every shared pattern in `offer_parser.py` is
now compiled with `re.ASCII` — except `normalize()`'s whitespace pattern, which
is the one place the Unicode reading is the right one, since JavaScript's `\s`
matches non-breaking spaces too. Tesseract with `-l eng` emits such characters
rarely; "rarely" is not "never", and two screens giving one card two different
verdicts is the exact failure a shared corpus exists to prevent.

`test_scan_pi.py` is the one that runs the whole thing. It drives the real
`main()` over a fake camera — nothing else is stubbed — and the camera is fake
so that it can hold the loop to account: it counts every capture request handed
out and every one given back, and notices a double release as well as a leak.
Every other suite covers a piece; this covers what they add up to, which is
where lifecycle faults live and nowhere else.

`rpi/testcards.py` draws the cards those two use. It is test-only and is not
imported by anything on the rig. It renders in either theme, so the same card
that checks the money in daylight checks it in dark mode.

The corpus includes the false positives that cost real money, because they read
as perfectly ordinary text. Each of these came off a real rig:

- `E 61 St & S Rhodes Ave` was read as `S 4S Rhodes`, which the loose money
  pattern turned into a **$45.00 offer** — a confident ACCEPT on a $7 job. The
  fallback for a dollar sign misread as `S` now insists on cents.
- `20 min (7.3 mi)` was read as `(73 mi)`. Left alone that does more than
  inflate the distance: the merger keys legs by distance, so it filed a *third*
  leg beside the real one and a 23-minute card reported **43 minutes and 81.4
  miles**. A leg is now checked against its own time and a lost decimal put back
  while it is still recognisable as the leg it came from.
- `ZIM`, out of map texture, parsed as a **21-minute leg**, which made a screen
  with no offer on it look like a complete offer. The minute unit must now be
  spelled out and the number must contain a real digit.

## If something is wrong

`python3 rpi/doctor.py` checks each dependency, the camera, and the calibration,
and prints the exact command to fix whatever is missing. It also runs the parser
against a known offer, so a green line there means the reading logic is sound and
the problem is the mount or the camera.

### Reading the log

The scanner's log is written to be pasted into a bug report. It says nothing
per-read — that would bury it — and everything that matters otherwise:

```
setup: capture 2328x1748, card ~549px on the sensor (floor 380), crop [0.00 0.40 1.00 0.60],
       warp 1800px, reader gets 900px, lens 4.00 dioptres
setup: exposure 16667us (a whole number of 60/120/240Hz cycles, so the screen should
       not band), gain 1.50 (tracking the screen)
setup: corners [[951, 300], [1456, 301], [1455, 1399], [950, 1398]]
read 1 found nothing usable (no payout in the crop, 1 in a row).
       Reader saw: '34 min (3.6 mi) total\nDollar General (925 Merlah Rd Nw)\n...'
screen not visible — is the phone lit and in frame?
health over 120s: 7 reads, 5 complete; median 259ms; 2 found no payout; screen
       brightness 190/205; banding 0.4; gain 2.10; crop [0.00 0.40 1.00 0.60];
       corners held, 7px from calibration (3px since last save)
```

The `Reader saw:` line is the one that settles arguments. In the example above
the crop is sitting below the payout — the text starts at the journey line — and
that is visible at a glance without needing the rig. Two rounds of fixes here
were diagnosed from exactly this kind of evidence: `S 4S Rhodes` out of a street
address became a $45 offer, and `ZIM` out of map texture became a 21-minute leg.

A screen the health line counts as "had a street on it and no address the rig
would accept" is quoted too, three times a minute at most, with what it was and
why no address came off it:

```
read 41: a street and no address the rig would accept (12 since start) - uber.nav:
       '<n> <Name> St NW' a door, no ", ST ZIP" after it; '<Town>, GA' a town, no street or ZIP
```

The reasons are a Trip Planner whose stops were read (they go to the server on
the sighting, which needs no ZIP), Uber's opened sheet, DoorDash's pickup
screen, the app's own idle screen ("a good place to wait" is all the street
there is), and for any other screen, line by line: a door with no `, ST ZIP`
after it, a cross-street, no house number, a town alone, a state or ZIP that
is not one. Over the owner's 📷 Snap pages of 12 Oct – 2 Nov most of what it
counted was planners and idle screens, not doors refused. Doors are quoted as
read: the log is the rig's own, kept on the Pi.

It counts only a screen a door could be on: one typed as a navigation screen,
the Trip Planner, a delivered screen, DoorDash's deliver, pickup or place
screen, one whose planner stops or opened sheet were read, or one whose
street-like line is in real words (a word of three letters with a vowel, and
no more than half the line noise). OCR litter with an "st" in it — one shift
counted 298 and quoted lines like `'a sie ee 2 e. ° ray st 1%'` — is counted
apart and never quoted (figures invented):

```
... 12 screens since start had a street on it and no address the rig would accept;
       286 unreadable screens since start with street-like words; ...
```

The `seen` row carries it as `streetUnreadable` beside `streetNoAddress`.

`health` lines appear at most every two minutes and only when reads have
happened, so a quiet scanner stays quiet. The same detail is on `live.html`
under **what the reader read**, which is quicker if you are standing at the car.

**Where a read's time goes.** The `median` on the line is the reader's own
clock, and on the road it ran two to five times the bench's (tools/pi_bench.py:
an Uber card 392 ms on the owner's Pi 4; the health lines 847–975 ms idle,
1.7–2.4 s on shift) while `ps` had the scanner at 42–72% of one core. So each
read is timed at every hand-over, and when the reads of a window spent 100 ms
or more median outside the read itself (`TIME_SAY_MS`), or one ran beside a
map-label read, the line gains one part:

```
time: wait 620 queue 180 pair 33 age 240 warp 40 read 390 acc 4 tell 10 ms median;
       1 overlapped a label read, 2 label reads, 1 nav/planner read; cpu 63%, load 1.20
```

`wait` is the motion gate holding a trigger until the picture settled, `held`
a trigger kept back while the reader was busy or the corners were disputed,
`queue` the hand-over to the reader thread and the finished read waiting for
the loop, `pair` the partner frame's capture, `age` how old the frame was when
the reader began, `warp` and `read` the reader's own (`ms.warp`, and the rest
of `ms.total`), `acc` the loop's settle, accumulator and rate, `tell` the
journal, emit and voice. A stage at 0 ms is left out. The CPU is this
process's, all its threads, as a share of one core over the window; the load
is the one-minute average. The figures ride the `seen` row as `time` whether
the line said them or not. The bookkeeping is a few clock reads and list
appends a read: 3 µs on the development box against a 390 ms read.

**One gate for every engine.** The 9 Nov shift (build 931c50c) put the read
itself at `read 979–1526` ms median, against 392 ms for the same card on the
bench with the service stopped, the process at 120–169% of a core and a load
of 2.1–5.3. Every tesseract the rig runs had been given its thread alone —
the paired frame, the rescue's two links started ahead, DoorDash's map label
— and a DoorDash card's first read can ask for five at once on four cores.
Now every engine call takes a slot first (`pipeline.OCR_SLOTS`, 4: one per
core), ranked: a card read (the paired frames, a ⌖ or planner read), then a
rescue link on a spare thread, then the map label, which besides reads only
while fewer than two engines are (`LABEL_BELOW`: never beside a paired read
in full flow). Neither lower rank is given a slot while a card read waits,
and each gives it back after every engine call. A link the chain has let go
of — the box's read found the payout, so the finder's read ahead of it will
never be asked — is stopped at its next slot instead of read for nobody.
Nothing about what is read or decided changes: tesseract gives one image one
answer, and the chain's rules are untouched.

Measured with `tools/pi_bench.py --busy` (below) on the development box,
four cores like the Pi, a new card every 1–1.5 s so a DoorDash card's first
read is always the rescue, 40 s a setting, 30 rescues each:

| slots         | rescue read | Uber read | DD remembered crop | loop tick p95 |
|---------------|-------------|-----------|--------------------|---------------|
| off (cf10ded) | 182–186 ms  | 70        | 94–95              | 9.6 ms        |
| 2             | **278**     | 70        | 94                 | 8.6           |
| 3             | 218         | 70        | 96                 | 8.4           |
| 4             | 190         | 71        | 96                 | 8.4           |
| 4, label < 2  | 182         | 69        | 94                 | 9.2           |

Two — the paired read's frames, the other cores the loop's, which was the
first guess — made every rescue link wait for the box's reads (30 of 30,
143 ms median) and the rescue read 50% longer, so it is four: never a card
read kept waiting, the label kept out from beside a paired read. Pinned to
two cores (a machine the engines oversubscribe) every setting read alike, the
rescue 313 ms. No tick of the stand-in loop was late at any setting.

**What it did not find is the gap.** Over the bench's busy load — paired
reads back to back, the label asked every 2 s, the map band, the live view
at 30/s — the reads on that box took what they take alone: Uber 70–72 ms
busy against 76 ms on the plain bench, DoorDash's remembered crop 94–97
against 98; switching off the label, the spare threads, the live view or
the map band moved no median by more than the run-to-run spread (±5 ms); and
three or more engines were reading under 5% of the time. Engines sharing
cores do not turn 392 ms into 1–1.5 s there. On the Pi the gate's effect is
an **estimate**: about nothing on the read the line prints — it never makes
a card read wait, and on this box the crowding it removes cost nothing —
with the label's 140 ms reads moved out from beside paired reads. Where the
Pi's time does go, two figures now say:

  - `tools/pi_bench.py --busy` on the Pi, service stopped: its `alone` row
    against its `busy` rows. Busy ≈ alone means the shift's cards themselves
    (real frames, the DoorDash share, second looks) are slower than the
    bench's, not the machine's other work.
  - the health line's new part, after `time:`, said when the gate held
    anything back or beside a `time:` part (and as `ocr` on the `seen` row
    always):

```
ocr slots 4, reads waited 0ms median (0 of 41 waited), label OCRs 3 of 12 waited
       +80ms median, spare OCRs 0 of 4 waited, engines at once 1:14% 2:54% 3:1%
```

`reads waited` is each card read's own wait for a slot (`ms.slot`), which
should stay at 0; `label OCRs` and `spare OCRs` the engine calls held back
for a card read's; `stopped as dropped` links let go of while waiting;
`engines at once` the share of the window each count of engines was reading.
A Pi spending much of its time at 3 or 4 is crowding its cores; one at 1–2
with reads at 1.5 s is not. `UBERSCAN_OCR_SLOTS=0` turns the gate off
exactly as before it (the line then says `ocr slots off` beside a `time:`
part); a number sets the slots. `--no-parallel` and the heat guard are
untouched: they stop the spare threads as before, and the gate has then
fewer engines to rank.

OpenCV's own pool is held to two threads at import (`pipeline.CV_THREADS`;
the setup lines say `opencv threads 2`). Left alone it was every core, so
the phone view's warp on the camera loop was split four ways across cores
the tesseracts held — 23 ms a frame on the Pi on 10 Dec 2026 against 5–9 on
the development box. `UBERSCAN_CV_THREADS=4` puts it back as it was; `0` runs
every OpenCV call on its caller's thread alone.

Accuracy, against cf10ded, over every rendered set this repo draws (the
1,076 frames under "The rescue's next read is started early", read in pairs —
two frames at once through `look_many`, each card's links ahead on the spare
threads — 2,152 frames, through two slots and through one, where 1,156 of
them waited for a slot): every frame the same payout, journey, crop, text,
rescue and finder's word, 1,318 with a payout on each side.

**Not done, measured.** Lowering the live view's rate while a read runs: the
view off altogether moved the busy reads by nothing (Uber 72 ms either way),
and its 5–6 ms phone-view frames are the loop's own, not the reader's.
Reading the paired frame only when the first is unsure: alone on that box a
single frame read 69 ms against a pair's 72 per frame, so the second frame
costs the read almost nothing, and it is the evidence `unsure_payout` and
the verdict's two agreeing reads stand on.

`corners` says three things, not two: `held` is the tracker following the
phone, `stuck` is a candidate found on every check that is not the phone, and
`lost` is no candidate at all. Both distances are given because they answer
different questions — how far the phone has wandered from where it was
calibrated, and how far since the corners were last saved, which moves.
There is no `crop moved` line any more: the mechanism that walked the crop
about looking for the card is gone, and the crop is what calibration set.

**libcamera is told to be quiet.** Opening the camera used to narrate itself at
INFO on stderr — which media node it bound, which yaml it read, the sensor
format it picked — seven lines each time, twice a run, all of which a
supervisor that tags stderr as an error files under errors. The lines actually
worth having (tuning file, autofocus, sensor mode) this program prints in its
own words, so `LIBCAMERA_LOG_LEVELS` is set to `*:WARN` unless you have already
set it. Warnings and errors still come through.

**If your log grows without end**, that is whatever supervises this, not this.
The `[system]`, `[SETUP]` and `[ERR]` tags in `logs/uberscan.log` are added by
the process manager that runs `npm start`; this program only writes lines to
stdout and stderr and never opens a log file. Truncate per run where that file
is opened — `>` instead of `>>` in a shell wrapper, or `flags: 'w'` instead of
`'a'` in a Node `createWriteStream`.

## Known limits

- The picamera2 layer — capture configuration, pinned exposure and focus — is
  **written but not tested on hardware**, because this was built without a Pi
  or a camera attached. It now pins the sensor mode, reads the motion gate's
  luma straight out of the YUV buffer, and only sets focus controls the camera
  actually reports, but none of that has met the real module yet. Everything below it (warp, crop, preprocess, OCR,
  parse, motion gate, tracking, crop placement, calibration, bench) is tested
  and passing.
- Timings are from x86, not a Pi 4. Run `bench.py`.
- Tested against a rendered replica with synthetic lens degradation, not a real
  lens pointed at a real phone in a moving car. The corner tracker in particular
  is tested against synthesised frames of a bright rectangle on a dark ground,
  which is what the detector keys on but is kinder than a windscreen at night.
- The crop assumes the card is aimed at the middle of the frame. It no longer
  hunts for a card it has lost, because it no longer has anything to lose — but
  the flip side is that a mount putting the offer in a corner needs aiming
  rather than fixing itself. Nothing here can fix a mount that was never good
  enough.
- Two card grammars are handled, a stated journey (Uber's `N min (D.D mi)`
  legs) and a stated deadline (DoorDash's `Deliver by H:MM AM/PM` with a
  distance on its own, and Uber Eats' `Est. delivery H:MM AM/PM • D.D mi` —
  see "Delivery cards, and where an offer went"), and nothing else. A layout change breaks parsing, which is why the typed keypad
  on `index.html` stays the reliable path.
