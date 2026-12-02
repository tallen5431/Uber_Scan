# What has been fixed, part two

The second half of [AUDITS-DONE.md](AUDITS-DONE.md), from the GPS on: the GPS,
the phone's scanner, the keypad, the service worker, the aiming, the camera, the
clock, the backup, the panel, the offers page, the advice, the server and the
tools. Split off in Dec 2026 when AUDITS-DONE.md in turn reached the
one-megabyte cap rpi/test_lint.py holds every tracked file to. The harness, the
reader, the order in the car and the maps stay in AUDITS-DONE.md. A new entry
goes under its own heading in whichever file holds it; rpi/test_lint.py reads
AUDITS.md and every AUDITS-DONE file as one ledger, so an entry may not be
claimed twice or open like another across them.

---

## Done, continued

### The GPS

**Every position the rig kept was two bare numbers, and `keepPlaces: false`
kept them anyway.** `rpi/gps.py` kept gpsd's lat and lon and threw away what
gpsd says about them, so a four-satellite fix and a clear sky's were the same
downstream. And `rpi/journal.py`'s header said `"keepPlaces": false` turned
off "a record of where the driver was" while every row kept the coordinate.

Each fix now carries `mode` and `err` (gpsd's eph, in metres, with epx and
epy when sent; an NMEA fix carries GGA's quality and hdop). There is ONE gate,
`gps.usable(fix)`: mode 2 or better, an error present and at most
`FIX_ERR_MAX`, and inside the existing staleness rule, with a word for why
not (unrated, nomode, rough, stale). The Phone puts the answer on every fix
it hands out as `ok`/`why`, so nothing downstream asks again, and `MV.fixOf`
reads `gpsOk`: the box a place is searched in, the trail and the stray test
all refuse a fix the gate refused, or one nobody judged. The journal writes
seven fields (lat, lon, gpsAge, gpsErr, gpsMode, gpsOk, gpsWhy) through one
`fix_fields()`, and `keepPlaces: false` drops all seven. Commit 491518c.

`FIX_ERR_MAX` is 50 m, measured rather than chosen: the owner's VK-162 reads
eph 27.8 on mode 3 indoors; real gpsd 3.25 made a four-satellite HDOP 6.8
stream mode 3 with eph 129.2, so mode alone bounds nothing; and on gpsd's NMEA
path eph is HDOP × 19 (2.6 → 49.4, 2.7 → 51.3). Through the real `MV.detour`,
20,000 random metro triples with the car moved 50 m in a random direction:
the "+N mi" figure moved 0.017 mi at the median, 0.054 at p95 and 0.062 at
most, and the half-mile call flipped on 11 (0.06%). Traps: quality is judged
before age, so a rough fix that went stale is still `rough` and is never
greyed in as somewhere the car was; the gate goes stale on the Phone's own
`stale_after`, not the module's, so one Phone cannot hold two rules. Checks
(test_gps 99 → 137, test_journal → 405), each made to fail by name, among
them 'a mode-3 fix at 129.2 m is refused as rough' (a mode-only gate), 'quality
is judged before age: ...', 'keepPlaces:false writes no position' and 'a fix
nobody judged is written as not usable'.

*Left failing by it, then fixed in the fixture.* The full run on q5/detour-fix
failed one check, `rpi/test_offerspage.py` '...near where the car actually was'
(499 of 500): its fixture rows carried `lat`/`lon` with no `gpsOk`, the shape of
a row written before the gate, and `MV.fixOf` now refuses such a row as
unjudged, which is what the gate entry above means it to do. The fixture was
stale, not the page: the three rows now carry `gpsOk=True` and all 500 pass.
Rows in the real week carry no position at all (0 of 1,166), so no driver's
history loses a box to this.

**The card reached the panel with no position on it, and the panel borrowed
one.** `rpi/scan_pi.py` now asks `phone.fix()` ONCE per landing and hands that
one object to the journal row and to the offer line, which carries the same
seven fields and the card's yardstick for the detour line above (miles,
whole, hasTotal, legs, toPickupMiles, milesUncertain, milesCorrected,
earlyLook). The line keeps them under `keepPlaces: false`, as it keeps pickup
and dropoff: it is what the panel shows now, not a record. `earlyLook`,
measured over the week: 27 offers carry "Early look / Order in progress" in
102 of their 105 frames, OCR spells it "Early took" and "Arder in progress",
and the pattern finds all 27 and no other offer. It is kept out of `parse()`
so neither port nor the corpus grows a field no judge reads.

The heartbeat carries the newest fix whatever its age (`Phone.latest()`,
judged stale past 20 s) plus `freshFor`, so the page greys a dot without a
copy of the rule. `server.js` needed no change: it relays the beat whole, and
test_server now holds it to that. Measured: 121 bytes a beat as relayed (240
→ 361), 108,900 bytes an hour while a panel is open remotely. Commit bdfd374.
Checks (test_scan_pi 473 → 492, test_loop 261 → 267, test_server 524 → 526,
test_gps 137 → 139): 'the offer line and the row carry the same fix', against
a fake receiver answering differently on each call, fails to a second
`phone.fix()`; 'the beat carries the newest fix even once it is stale, judged
so' fails to `fix()` in place of `latest()`.

`rpi/README.md` now says how the USB receiver on the owner's rig is run, as
seen rather than "untried": gpsd 3.22 with `"driver":"u-blox"`, mode 3 at eph
27.8 m indoors, a static hold that keeps a parked receiver exactly still (so
a parked scatter test is not an accuracy test), and whether gpsd's u-blox
path reports the receiver's own accuracy or derives it from HDOP stated as
unmeasured. "The Pi has no GPS" and a `--gps` help naming only a phone app are
gone (commits e721a72, 72d61a8).

**A 📷 Snap keeps where the car was whatever `keepPlaces` says, and the
driver was told otherwise.** status.json is what `/api/status` answered (the
offer line's fix and the beat's), and reader.json has carried the fix at the
press, and the card's text, since before any position was added. Neither
README put a snap outside the setting, so a driver who turned it off was told
their positions were not kept, with up to a hundred folders of them on the
Pi. Said rather than honoured, on purpose: status.json is written by
`server.js`, which does not read the scanner's settings (the reason the mark
and pair rows already sit on the same list), and a snap is a picture of what
the panel showed, addresses and all. Dropping only the position from
reader.json would make a snap that kept the addresses and claimed to follow
the setting. A later change that makes snaps honour it has to make `server.js`
aware of `keepPlaces` first. Commit 6f0bac0. Checks: test_loop 'a snap keeps
where the car was even under keepPlaces:false, as rpi/README.md says' (fails,
getting None, if `reader_record` drops the fix); test_lint "rpi/README.md's
keepPlaces text says a 📷 Snap is outside it" and "...and so does
README.md's".

**The VK-162 under gpsd's binary u-blox mode froze TPV lat/lon for a whole shift, and the gate passed every fix.** Five consecutive TPVs had bit-identical lat/lon while their ECEF moved (+0.11 m x, -2.65 m y), and 1.5 h of driving later the heartbeat still carried the same point, 0.6 s old, gpsOk true; that ECEF lay 3,048.6-3,048.8 m west of the frozen lat/lon (east-west part, which needs no altitude). `rpi/gps.py`: parse_line derives lat/lon from a TPV's ECEF (Bowring; worst 4e-7 m over eight points) and uses them, `source:'ecef'` with a note, when gpsd's pair is more than ECEF_AGREE (50 m) away. Phone records `heldFor` and `heldMoved`, and `usable()` refuses `frozen` past FROZEN_AFTER 5 s while speed or ECEF speed is over 2 m/s or the ECEF has moved more than 25 m; a parked static hold passes. The panel says "GPS stuck on one spot", and map.html no longer calls every refusal "too rough". README: `GPSD_OPTIONS="-n -b"`, then replug the receiver (the rig now runs NMEA0183). Not recorded: the journal and heartbeat carry no `source`, so a fix taken from the ECEF looks like any good fix there. Checks: test_gps 139->171, mapview 420->423, test_layout 2133->2174 (with the map show), 13 mutations of `rpi/gps.py`, three of `map-view.js`, one of map.html and one of the layout table, each killed by name.

**Map view follows the dot, at its edges.** The driver asked for it ("visually it would be best for me to know it is working right"), which overturns the rule above that the map never follows. A fresh dot leaving the middle 60% of the map pans `live.html` to it at the current zoom; a grey dot or a refused fix moves nothing. A drag or a hand zoom pauses following and the corner says "not following"; ⛶ Map fits and resumes. A zoom within 1 s of the page's own fit or pan (OWN_MOVE_MS) is not the driver's. The same card in a new message no longer refits the view, which had pulled it back every 4 s. Measured with Leaflet 1.9.4 in the panel's 500x472 map along three straight 10 mi lines: 0.8-1.4 new tiles per mile at zoom 13, 2.1-3.2 at 14, 3.0-6.0 at 15, plus 6-9 on entry; 5-28 pans per 10 mi against 200 for panning on every beat, for nearly the same tiles. Tile bytes not measured. `map.html` still fits once and never follows.

**Map view dropped the held order's pin when the next card landed.** The rig still held the order (minutes 38, held 798 s), so the hold had not expired. The page learned the held end only from a ready reading (the Took reply cleared `heldEnds`, a ⌖ read changed only the button); `mapWants`' key ignored which place is the held end; and the held address carried OCR litter before the door ("ss be 4 1610 ... Blvd"), searched as a street name. Now the mark reply carries `held` and a ⌖ read filed onto the hold carries `holding` (`heldForPanel`), the key names the held end, and `MV.searchText` drops a run of short non-capital tokens before a house number, for the search only. Open: a deadline-derived delivery's hold can end early (10 min left gives 25 min).

**The held order's pickups are drawn.** Map view pins each Trip Planner pickup with a street (held card's disc, door-level, litter cleaned), as a green ring "◎ held pickup", and draws car → pickups → held end as straight lines. The planner parser puts a directional that wrapped to the town line back on the street ("... Parkway" / "Northwest, Harrowen, GA 90660"). Leading name litter ("oe ") is dropped for display. Open: the detour figure still ignores the held pickup; the map does not know the car reached the restaurant.

**GPS drop.** With the held end pinned at door level (Map view posts it to `/api/held-end`; the server re-checks it with map-view.js's own `searchPlan`/`hasDoor` and keeps it only for the current hold and dropoff text), a car within 75 m + the fix's error (at most 125 m) for 45 s that then reads beyond 300 m on two good fixes puts the order down through the same `putDown` as Drop, the row marked `by:'gps'`. Only gpsOk, fresh fixes count. The panel says "at dropoff", then "dropped · left the dropoff". Known risks: a customer within about 125 m of the restaurant; 45 s stopped in traffic near the door; with two orders, only the last Took's door.


**The GPS drop armed only once Map view had been opened on the held order.** The driver: GPS arrival should arm without opening Map view. When the hold's dropoff is set or changes — ✓ Took with a card dropoff, ⌖ Scan, a sighting filed onto the hold — or a hold is restored at boot, and `NUCBOX_SEARCH` is set, server.js asks the NucBox itself (`searchHeldEnd`) by Map view's own functions: `searchPlan`'s street in `discBox` round the HELD card's disc, chosen by `pickInDisc`, kept only at door level and marked `by: 'server'`. One search per hold and dropoff text; a failure is asked once more after `NUCBOX_RETRY_MS` (30 s, chosen, not measured). Never the public geocoder; with `NUCBOX_SEARCH` unset nothing is sent. The first valid pin for a text wins (the page's later post is a no-op), and an answer for a hold or text that has moved on lands on nothing. /api/status says who pinned it (`endBy`) or why not (`endWhy`, only of the text it was given for). The relay and this search build the question and read the answer in one place (`nbxSearchTarget`, `nbxHits`). A second door test after `pickInDisc` could never refuse anything — `pickInDisc` keeps only answers that carry the house number — and was deleted in the verification pass. Checks: test_server '[auto arm]' 11 (8 with the lane; a hold restored at boot, and a reason not said of a new dropoff, added when undoing `armHeldEnd` at boot and the `endWhyFor` guard failed nothing); 14 mutations, each killed by name.

**The GPS drop's first numbers were guesses, and a door near the restaurant would end the order as the car left with the food.** Replayed against the driver's 12 Oct drive outside the repo (385 min, 23,163 fixes, 96.5% passed by the gate): parked, the fixes scattered 3.4 m from the stop's median at p50, 22.7 m at p99, 34.7 m at worst, while the receiver's own error read 27.6 m at p50; no parked fix was past 75 m, none past 300 m. The arrive radius is now 75 m plus the fix's error capped at 25 (100 m at most; it was 125). DWELL is 60 s (was 45): of 53 still stops of 45 s or more, 7 were under 60 s, and the three real doors held the car inside for 184, 243 and 794 s. A run of gate-refused (`rough`) fixes, up to 60 s with no silence over 20 s in it and good fixes inside on both sides, keeps the dwell without counting toward it; silence still resets after 20 s. LEAVE is unchanged (300 m on two consecutive good fixes; no false departure in the replay). The restaurant guard: a door within 150 m of a held pickup Map view pinned (POST /api/held-pickup, the newest 4 kept) is not armed, and /api/status says 'door next to the pickup'. That guard, not the radius, is what stops the restaurant: a door 50 or 75 m from each of the three restaurant stops, eight directions each, arrived 24 times of 24 at 125 m and at 100 m alike; 100 m away it arrived 1 of 24 at 125 m and 0 at 100 m; a door at the restaurant would have put the order down as the car left with the food, 21 and 43 min early on the two orders whose wait came after the Took. (The lane's commit and comment had the 1 of 24 as the 50-75 m doors at the 100 m radius; the comment now says what the replay measures.) Checks: test_server '[gps tune]' 9 (5 with the lane; refused time not counted, silence after a refused fix, a refused run past 60 s, and the fix's own error under the cap, added when undoing each failed nothing) and '[gps drop]' restaurant guard 4 (a pin for another order refused, added); test_dashboard 1 (the page posts the held pickup's pin, added). 13 mutations; 12 killed by name, and one is equivalent: `refusedTo !== null` adds nothing to the silence test beside it (`fix.at - null` is never under 20 s), so no check can tell it from its absence. Open, closed 18 Oct (the server pins the restaurant from the card, below): the guard needs the pickup pinned by Map view; a pickup never placed leaves a door beside the restaurant armed.

**GPS logs grew 5.4-9.0 MB an hour with nothing removing them.** tools/gpslog_tidy.py, run from Start.sh before gpspipe, gzips finished logs (4.6% of size) after reading the copy back, and deletes compressed logs past 60 days; dry run by default, confined to its directory, idle on an unset clock. Checks: tools/test_gpslog_tidy.py 45.


**Nothing measured what an offer really took.** `tools/shift_report.py --journal … --gps ~/gpslog --day YYYY-MM-DD [--csv]` gives one row per order taken: card pay, minutes and miles beside actual minutes (Took to end) and GPS miles (gate-passed fixes through `gps.Phone.take`, the panel's own gate; gaps over 60 s bridged and flagged; steps under FIX_ERR_MAX not counted), stops before a visit and at the door, whether another order was carried, and card pay over actual hours; medians by app and card-minutes band over reliable rows. A report: nothing imports it, no cost, no $/mile, no minutes from distance, no recommendation, no place or coordinate printed (each checked). Replaced orders and orders with no drop row are unreliable. 12 Oct: 7 taken, 4 reliable; two Drops were pressed well before the door, so its medians flatter the day. Checks: tools/test_shift_report.py 61; 25 mutations, each killed by name.


**An expired order left no journal row.** `heldOrders()` put an order past its clock down and wrote nothing, so `tools/shift_report.py` read an expiry and a lost hold alike as "no end". `expiredRows` writes `{kind:'drop', by:'expiry'}` dated at `holdEnds`, once per order: `holding.json` is rewritten first, so an order found expired at boot gets its row then and never again. shift_report reads it as "expired": not timed, unreliable, out of the summary. 7 mutations, each killed by name. Open: a power cut between the file write and the append loses that one row.

**An end-of-shift summary was worked out by hand, and a gap in the GPS log read as a stop.** On 16 Oct the rig was off for about 13 minutes while the car was driven a few miles. A stop detector that joined the fix before the gap to the fix after it called the whole gap a stop at start, and put the departure 10 minutes late. `tools/shift_report.py` now prints the shift's totals above the per-order table, from the same GPS reader and gate: rig on and off (the first and last usable fix), every gap over 60 s with its length and the straight-line distance across it, left start and back at start (beyond and then within 150 m of the first fix for 5 min or more), miles, minutes moving and stopped (speed under gps.py's measured 1 m/s), every stop of 4 min or more by time, length and miles from start to 0.1 (distance only: a ring around a point never printed; kept, not judged identifying), and the order count. A gap cuts the log. Its miles are not counted (the per-order miles still bridge it, and say so), no stop runs across it, its minutes are neither moving nor stopped, and a departure or arrival seen first after a gap is printed at that fix with "may have been any time from" the gap's start. A parked receiver adds no miles: a step needs JITTER_M and a fix that does not read parked. START_M, AWAY_S and LONG_STOP_S are chosen, not measured. Text only; the CSV is unchanged. Card against paid is not attempted, because the rig has no earnings. No panel control. Checks: tools/test_shift_report.py 76 → 129; 15 mutations (5 on the gap rule, 3 on parked jitter, 2 on printing a position), each killed by name.

**Today's shift could only be read at the rig, by a command (the owner, 22 Oct 2026).** tools/shift_report.py printed the totals, the orders and the Pinning section to a terminal on the rig, after the shift; on the phone, over the VPN, there was nothing. Now `shift.html` (◷ Shift on the route view's bar beside ▤ Offers — made by live.html only in ROUTE_VIEW, so the panel's bar is still its six; and a line near the top of the offers page, whose bar already holds six links at 360px) shows the driver's day now as the report computes it: the totals (rig on and off, left and back at start with "any time from" after a gap, miles between fixes only, moving, stopped, the gaps and the 4-minute stops by time, length and miles from start), each order's card pay, minutes and miles against actual minutes, GPS miles and actual $/hr, how it ended, reliable or not, its notes, the Pinning lines and rate, and the summary by app and band — upright, read-only (it sends only GETs), no address and no coordinate. **Run, not ported:** GET /api/shift (`?day=YYYY-MM-DD`, default the driver's day by advice.js's DAY_STARTS_AT) runs `shift_report.py --json` once per request and passes it through untouched. The report leans on gps.Phone.take (the one fix gate) and offer_parser.screen_type, both Python on this rig only, and on its own gap, stop and start rules — the ones the 16 Oct summary got wrong by hand — so a JS port would be second copies of all of it drifting with nothing to say so; the cost is a child process (1.32 s on the real 12 Oct shift here), so the answer is kept SHIFT_CACHE_MS (30 s) per day, a request during a run waits for that run, the child runs at nice 10 and is killed after SHIFT_TIMEOUT_MS (60 s) or 4 MB; no journal yet is an empty one (os.devNull), GPSLOG_DIR empty is "no log". `--json` (as_json) is built field by field — no offer id, no text, no place, no position — times in epoch ms, durations in seconds, distances in miles, each order's Pinning as the text's own phrase. Settled stands: the report describes and recommends nothing, and nothing decides on it; the test that held "nothing reads the report" now holds that server.js and shift.html are the only files that name it, and that server.js names it only inside the one section that runs it. No auth change: the page is on the rig's port like every other, reached over the VPN. Checks: tools/test_shift_report 141→159 with the panel's Undo entry's ('[json]' 12: the keys, the orders by number with no id, card against actual, the totals in ms, the Pinning phrase and rate, no log, no place, no coordinate; the readers check); test_server 1052→1077 with the panel's Undo entry's ('[shift]': today's day and the report's keys, an undone Drop no end, the totals off a GPS log, the Pinning phrase, no address, place or coordinate in the answer, the cache, a bad day refused, another day empty); test_dashboard 1368→1385 with the panel's Undo entry's ('[shift page]' at 390x844 and 360x640: every section, an order and a Pinning line each, no sideways scroll, nothing under 12px, the two links 44px, the report's words, no write; '[route view]' now ▤ Offers and ◷ Shift). Fast lane: not mutation-tested, the full suite not run. Open: shift.html is not in test_layout's PAGES (measured upright at the phone's two sizes only, by test_dashboard); the page does not refresh by itself ("Again" asks once more); a day past the GPS logs' KEEP_DAYS has no totals.

**A held card stamped rough had no disc, so its end was never searched.** The owner's 17 Oct afternoon: an Uber order taken downtown, its door filed by the Trip Planner, and /api/status said `endPinned: false, endWhy: 'no card fix'` for the whole delivery, so GPS arrival never armed. The held card's stamp was mode 3, 0.2 s old, gpsErr 73 m, refused by `usable()` as `rough` (over FIX_ERR_MAX 50 m), and `MV.discFor` → `cardFix` → `fixOf` refuses anything not `gpsOk` — though the disc it anchors was 10.8 mi, against which 73 m is 0.045 mi. Now `discFor` asks `discFix`: a fix the gate passed as before (not widened), and a fix refused ONLY as rough (`roughCentre`: `gpsWhy` 'rough', mode 2 or 3, gpsAge 0 to `GPS_STALE_AFTER_S` = gps.py's STALE_AFTER since `usable()` says rough before it asks the age, lat/lon finite, gpsErr at most `ROUGH_DISC_MAX_M` = 200 m) centres a disc widened by `ROUGH_WIDEN_K` = 2 × its error (the triangle inequality makes a centre off by e sound at R + e; the doubling is for eph's unknown certainty downtown). Both 200 m and ×2 are chosen, not measured: no journal or fixture in the repo carries a real gpsErr. 200 m holds the design study's 129.2 m mode-3 stream and is HDOP 10.5 on gpsd's NMEA path; over it the estimate itself is in doubt and there is no disc. `usable()` now asks frozen BEFORE rough, so a rough word promises the lat/lon was not stuck (a stuck and rough fix is `frozen`). Consumers checked: server `searchHeldEnd`/`armHeldEnd`/`searchHeldPlace`, `discBreak`, `armHeldPickups`/`searchHeldPickup` (all search discs: widened), Map view's `askNucBox` and disc drawing (`discShape`, `located`, `nbxRefusal`: disc-centred, widened), `stretchInDisc` (a mark only, no figure); `cardFix` itself is unchanged, so the panel's detour start (`here`), `cardRefuses`/`againstCard`, `fixLine` and the "ROUGH FIX · on your order's card ±73 m" chip, the beat's `countableFix`/`refusedFix`, `hereDot`, map.html's trail and the restaurant guard (pins, not fixes) all still refuse a rough fix as the car's position. Checks: tests/mapview.test.js 16 (widened by twice the error, no-yardstick widened, 2D, at/over the cap, stale/at STALE_AFTER/no age/negative, no mode/mode 1, no error, frozen/stale/nomode/unrated/unjudged still null, NaN, cardFix and the chip unchanged, no accusation); rpi/test_server.py 3 (held card stamped rough + Trip Planner door through tests/fake-nucbox.js: pinned by the server from 'planner', arrival counted; 250 m still 'no card fix'); rpi/test_gps.py 2 (frozen before rough); rpi/test_lint.py 3 (the order, STALE_AFTER copy, cap above FIX_ERR_MAX). 13 mutations, each killed by name.

**An order with no Trip Planner read had no restaurant for the guard, so a door beside the store was armed (the owner's decision of 18 Oct 2026: the server pins the restaurant itself).** The guard above read only pickups Map view posted and, since 3ca870a, the Trip Planner's pickups the server searched; a DoorDash order (no planner at all) or an Uber order whose planner the rig never read held no pickup, and `searchHeldEnd` armed a door 60 m from the store all the same. And the hold kept the store's NAME: the door DoorDash prints under it (`pickupLine`, b418b12) stayed on the offer. Now ✓ Took carries `pickupLine` onto the hold (a string, else null), and with `NUCBOX_SEARCH` set server.js asks the NucBox for every pickup address on record that has a house number (`pickupAsks`, the named check `pickupDoorPlan`): the planner's pickups (`from: 'planner'`), a `fields.pickupAddr` a planner or place popup filed (its own `from`), `pickupLine`, and an Uber card's "Store (<n> <street>)" (`from: 'card'`). Each is asked as the held end is: searchPlan's street in discBox round the held card's disc (`discFor`, a rough fix widened), pickInDisc at door level, one search per hold and text, one retry after NUCBOX_RETRY_MS, the street-type retry (streetRetry, retryWanted, pickRetry, afterRetry; the street asked kept as `asked`), never the public geocoder and never the store's name. A pin joins the list POST /api/held-pickup fills (keepPickupPin, the newest 4), `by: 'server'`. The first valid pin for a text wins, the server's or Map view's: a later post for that text moves nothing, and a pinned text is not asked again after a restart. /api/status's `holding`, and each entry of `orders`, says `pickupsPinned`, `pickupsHow` ([{by, from, asked}], `by` null for Map view's post) and, with nothing pinned, `pickupsWhy` ('no house number', 'no card fix', pickInDisc's refusals in END_WHY's words, 'NucBox down'). With `NUCBOX_SEARCH` unset it asks nothing and says nothing. With two orders or an add-on trip, each order's own card is asked under that order. One change is on purpose: a planner pickup with no house number is no longer asked for its street. 3ca870a kept any agreeing answer, which is a point somewhere on a mile of road: it withholds the drop from any door within 150 m of that point, and it is the circle visitPickups marks the restaurant visited by. Map view still pins and posts such a pickup. A card-door pin is named by its text, so visitPickups can mark it visited (a `visit` row) as it does a planner's. `Assemble.heldPickup` also compares `pickupLine` and the bracket's door (`bracketDoor`, the same expression as map-view.js searchPlan's, which test_lint holds equal), so a navigation screen showing the store's door is refused as 'a pickup'. That closes the DoorDash pickupLine entry's Open note for heldPickup. The fake NucBox gains a restaurant 60 m from the door at 1985 Vosk Parkway; every name and address is invented. Checks: rpi/test_server.py 911 → 929 ('[server pickups]' 14: a DoorDash `pickupLine` pinned and the 60 m door 'door next to the pickup', Uber "Store (1981 Vosk Pkwy)", no house number asked nothing, a non-string `pickupLine` not kept, the type-word retry, first pin wins, a nameless post at the same position, restart restores and asks nothing, a popup's door beside the card's bracket, two orders, NucBox down asked once more, Map view's post; '[held pickups]' 2 and one changed, since a pickup outside the disc is now retried without its type word; '[auto arm]' 1; '[rough disc]' 1); tests/assemble.test.js 304 → 308; rpi/test_lint.py 356 → 358. 37 mutations: 36 killed by name; one was equivalent (a string test in `bracketDoor` that `exec` already makes), so the test was removed. The first run also left one alive (the card's bracket ask hidden by the field holding the same text), and the popup check now covers it. Checks that could never refuse anything were taken out before the run (a second first-pin test in the answer path, a disc test in the hook, a dedupe). This closes the guard entry's Open note: the guard no longer needs Map view. Open: a pickup with no house number anywhere on record is still unguarded unless Map view pins it; /api/status says `pickupsWhy: 'no house number'`.

**A pickup door with its town line lost was never searched (19 Oct night).** A Trip Planner pickup read "840 <Name> W. <Name> Parkway" with no town under it, and searchPlan read a place with no comma as a merchant's name, so the server's pickup pinning said "no house number" and nothing pinned the restaurant for the guard. `MV.bareDoor` now reads a text with no comma that opens with a house number, has a name, and ends in a street type (STREET_TYPES, a quadrant after it or none) as a street with its door; the disc bounds the search where the town would have, door level only (pickInDisc). One rule in searchPlan, so the held end, the planner's, the card's and DoorDash's pickup texts all take it. A name that opens with a number and ends in no type ("1000 Degrees Pizza") stays a name. Checks: mapview 3; test_server '[held pickups] a door with no town ...' (end and pickup both pinned by the fake NucBox). Mutations (catch-up, 21 Oct), bareDoor only: 8 run, 7 killed by name, 1 equivalent. 3 killed by the existing three checks; the opening `w.length < 3` was equivalent (the same count is asked after the quadrant comes off) and is gone, after which the final count is killed by "77 Ln"; the house number, the name word and the trailing dots survived and are killed by mapview's "...a name of three words ending in a type but no house number stays a name, as does a number and a road number" and "...with the reader's dots after its type, left off". mapview +2.

**A door on a court the NucBox held without its house numbers never armed (the owner, 19 Oct).** The Trip Planner gave "306 <Name> Ct, <Town>" right; the NucBox's Nominatim held the court and not house 306, so `endWhy` was 'no house number', there was no pin, and GPS arrival never armed. Common in subdivisions: OSM has the street, not the numbers. Now, after the door search ends 'nodoor' and the place fallback found nothing or had no place to ask, and only with `NUCBOX_STREETS` set, server.js `searchHeldStreet` asks the street index once (new `/api/streets/whole`, streets.js `whole`: every street of the name as printed, by `match`'s rules, that has a way inside the disc's box, each WHOLE — its ways joined at shared nodes, so two same-named courts are two streets — with its length and, up to `WHOLE_LINE_M` 2 km, its polylines). The rule (`shortStreetIn`): `how` exact, dir or junk (an ocr read is not the same name); exactly ONE such street touching the held card's disc (one too long to send its shape counts: unknown is not none); and its whole length at most `SHORT_STREET_M` = 600 m, CHOSEN, not measured (no subdivision geometry in the repo). Then the pin is `by: 'street'` with `lines` and `metres`, and arrival, LEAVE and the restaurant guard all measure to the nearest point of the polyline (`pinMetres`, MV.nearestOn), with the same ARRIVE_M + capped error, DWELL 60 s, LEAVE 300 m on two fixes and PICKUP_GUARD_M 150 m. Otherwise the earlier refusal stands unchanged. Cached (nbxCache), never the public geocoder, nothing with `NUCBOX_STREETS` unset. The panel says "● armed by street" (live.html, that string only). The NucBox runs this server.js and needs a pull and restart to answer `/api/streets/whole`. Checks: tests/streets.test.js 88 → 95 (one court of two ways measured whole past the box, two courts of one name two streets, a street past 2 km said by length alone, no box, the endpoint and its box refusal); rpi/test_server.py 971 → 981, '[street arm]' 10 (a short court armed by street and asked once; arrival at its far end, 270 m from the pin's point; staying near; leaving drops once by the GPS; a 1.2 km road refused; two courts refused; the cache; a pickup 55 m from the street's far end disarms it and nothing drops; `NUCBOX_STREETS` unset asks nothing). Mutation testing skipped (fast lane). Open: the cap is a guess, and a street pin's lat/lon is its first node, and whether any page draws that point as a door was not checked. Mutations (catch-up, 21 Oct): 16 run, 16 killed by name. streets.whole 4 (the union at shared nodes, WHOLE_LINE_M, a street with no way in the box, no box): killed by the existing shapes. server 12: 6 killed by '[street arm]' and '[auto arm]'; 6 survived and are now killed by new '[street arm]' checks: an `ocr` read is refused ("21 Eliis Ct"), a court beside a street of its name too long to send ("40 Quarrel Ct") is one of two, one court touching a 0.7 mi card's disc and the other only its box arms ("77 Fennick Ct"), the street after a place found nowhere and after one too short to ask, and a read with no type word is not asked even where the index holds a street of that bare name ("12 Pembury"). The fake NucBox gains Ellis Court, the two Quarrel Courts and Pembury (invented). test_server +6. Mutations (catch-up, 21 Oct; the panel's string only): 2 run, both survived — no check read "● armed by street" — and are now killed by test_dashboard '[street arm] an end the server armed by the short street says so' (said as "● armed", said as "● armed by place"). The offers page's In car list said "● armed" for a street pin where the panel says "● armed by street"; journal.html's endSaid now says it too (test_offerspage '[in car list] four in the car').

**Map view said NO PIN over a held end the server had armed (the owner, 19 Oct).** With the end armed by street on the short street, Map view's own search showed "NO PIN · 305 …, street found, not that door" and drew no D: neither /api/status nor the beat carried the pin's point. Now heldEndState carries `endAt` ({lat, lon} of the pin, a street pin's first node; null with none), so /api/status, the beat and the mark reply have it, and live.html keeps it on `heldSaid`. In askNucBox, when the held end's own search finds no point and the server pinned that same end text (`serverEnd`: endPinned, endBy 'server', 'place' or 'street', endAt), the server's point is drawn as D in place of the refusal, and never posted back; a pin of Map view's own post (endBy null) is not taken. The map's key carries it, so a pin learnt on a beat redraws. Checks: test_dashboard '[server pin]' (drawn at its point, no "not that door", endBy null not drawn); test_server's beat and mark-reply shapes. Mutation testing skipped (fast lane). Open: the D is drawn at the street's first node, not where on the street the door is. Mutations (catch-up, 21 Oct; live.html): 6 run, 1 killed by the existing check, 4 survivors killed by checks added here, 1 equivalent. 'street' out of SERVER_PINS killed by '[server pin] Map view draws the held end the server armed by street as D'. Survived and now killed by test_dashboard '[server pin] ...nor a point the server does not say is pinned; and a pin the server makes later, said on a beat for the same card, is drawn then, and never posted back as Map view's door': `endPinned` not tested, the server's pin posted back to /api/held-end (an end text "4821, Kestrel Dr" that MV.hasDoor reads as a door), the pin left out of the map's key, `endAt` not kept off the beat. serverEnd's test of the end text against heldSaid.dropoff was equivalent (it is only asked for `heldEnds`, set with heldSaid from the same description) and is removed.

**How long the car waits at a restaurant was measured nowhere the rig could read it back (the owner, 22 Oct: "make the tool more hands-free and better for optimizing deliveries").** The on-time hint allowed a CHOSEN `PICKUP_ALLOW_S` = 300 s at every pickup, and the shift report's restaurant minutes were printed per order after the shift and read by nothing. **History:** server.js keeps one wait per held order whose pickup was pinned and visited BY THE GPS (visitPickups' `visit` row by 'gps'): from the start of the dwell that arrived (`dwellFrom`, on the pickup's record in holding.json, so a restart while waiting keeps it) to the last counted fix inside the arrive radius (stepAt's new `nearAt`, which changes no answer stepAt gives) — not to the visit, which is written a minute of driving later (96 s and 56 s on 12 Oct). Keyed by the pin rounded to `STORE_GRID_DEG` = 0.0005° (about 55 by 46 m here) and the store's name as Assemble.storeKey writes it; the name is the card's pickup less Uber's bracketed street (Assemble.storeOf, now exported), else the Trip Planner's name for that stop, and a "name" that starts with a house number or holds an " & " is no name and is not kept. Two stores visited together at one stop are one wait, under the pin the car stood at; a planner's visit has no dwell and no wait. Kept in rpi/store-waits.json beside the journal (git-ignored, with its `.part`; test_lint found both): the newest `STORE_WAITS_KEEP` = 10 waits of each store, `STORE_WAITS_MAX` = 500 stores waited at most recently, the rounded cell and nothing finer, written through a temporary and a rename, a file that does not parse said at boot and rewritten by the next wait. **Not backfilled:** a `visit` row carries the hold, the pickup's index and when the car had left, and by the journal's Settled rule no position; the pins live in holding.json only while the order is held, and no row holds a dwell's start. So nothing in the journal can be keyed by a store's place, and the history begins with this build; the visit rows are unchanged (checked). **Said:** `storeWaitFor(name, pin)` gives {n, avgMin, medianS} over every store of that name (sameStore, one i/l slip) within `STORE_NEAR_M` = SAME_SPOT_M (150 m) of the pickup's pin, or, with no pin, a name that is not a chain's (Assemble.chainName) whose stores on record are all one place; under `STORE_WAITS_MIN` = 2 visits, nothing. The reading carries `storeWait: {n, avgMin}` for the held order's own card (its first named pickup pin) or the offer (its pin from the early search when the offer line on record is this card, the line's pickup where the reading names none), and live.html's place line says "waited ~4 min avg (3) ·" after the same-store note, before the pickup (waitNote; its own separator, since the 3.5" hat puts the note's away), the mean in whole minutes, at least 1. **Hint:** onTimeInputs allows each pickup that store's median (`aWaitS` for the held order's pickup ahead, `bWaitS` for the offer's), PICKUP_ALLOW_S with under two on record; the verdict, the state, the range and the pair row's fields do not move. Descriptive only: no floor, no pace, no minutes from distance — every second in it is a clock reading less another. **Report:** tools/shift_report.py prints "Restaurant waits": by store name, the day's orders whose pickup the GPS visited once, with a stop found before the row, their count and median restaurant minutes; a planner's visit, two visits or no name are counted apart. The store's name is the one thing off a pickup the report prints, there alone; the bracketed street, the dropoff and every coordinate still never (checked). Checks: rpi/test_server.py 1052 → 1063 ('[store waits]': a 3-minute stop one wait of 180-190 s; kept at the cell, the name less its bracket; one visit says nothing; a second joins the first; a door is kept under no name; two visits, no pin: `{n: 2, avgMin: 3}`, the verdict the reading's own; another store none; the visit rows unchanged; after a restart; through tests/fake-nucbox.js, the 11-minute offer that is "② late ~3" with 300 s is "both on time" with a 60 s median and "② late ~8" with 600 s, and one wait leaves it ~3 with no note), rpi/test_dashboard.py 1368 → 1371 (the note after "same store as in car", nothing else on the card moving, none for one visit, alone with no order held, ~1 min under half a minute), rpi/test_layout.py 4330 → 4336 ("waited ~12 min avg (10)" whole on the address line after "same store as ②" at 1024x600 and 800x480 in both pictures; on the 3.5" hat that card's address line is put away, and the note with it), tools/test_shift_report.py 141 → 148 ('[waits]'), rpi/test_lint.py 357 → 359. Fast lane: not mutation-tested, the full suite not run. Open: on the 3.5" hat, where the address line is put away (measured under an offer with two orders in the car), the note goes with it and is not moved to the pair line; the hint's held pickup is its first named pin, not the planner's next; the history is per rig, and a store's first two visits say nothing.

**Six of nine pickups had no wait because a wait needed a pin (the owner, after the 7 Nov 2026 shift: "tonight seemed worse than usual with long wait times for many restaurants" … "I seemed to spend too long waiting for orders that reduced how much I could make substantially").** The shift report for 2026-11-07: 7 reliable orders, median actual/card 1.32 (usual 1.13), a 14-minute card that took 31.6 ($34.89/hr card, $17.45/hr actual) — and "Restaurant waits" measured ONE store (16.8 min), with "1 order waited with no one store to put it to": the wait was measured only at a pickup's GPS visit, and 6 of the 9 pickups were unpinned ("not inside the card's reach", "no door, place not found", "no house number"). **Report:** tools/shift_report.py `stop_waits` times a pickup with no GPS visit off the stop pattern: the first stop of `STOP_WAIT_MIN_S` = 120 s or more after the Took (stops(), the file's own rule: every fix within STOP_M of the first) that does not run into the order's end (`e >= end - NEAR_S`: the door) and is not another order's (another order's GPS visit or end at it, by dwell's rule) nor this order's own GPS visit; on a batch (the record's `card.stores`, two or more) one stop per unvisited pickup in the record's order. A GPS visit's minutes now go to the pickup its row names (`visitsPickup`, `visitSpans`). `waits()` gives per store n, `visits` and `stopWaits` apart, the median and the worst, a stop two orders shared once; the text adds a line per order (its wait, how found, card minutes against the clock split into waiting and the rest, card $/hr against actual), the shift's minutes at stores and their share of the rig's logging span, and "what waits cost" (`wait_totals`), all descriptive; the `--json` carries minutes and `from`, never a store's name (its "no place" check stands). With no log, the record's `stop` is read and said "the server's". **Server:** `stopWatchStep` keeps the car's stops off each beat's fix (within `STOP_WAIT_M` = 50 m of the first, no silence over GAP_MS, `STOP_WAIT_MIN_MS` = 120 s; in memory, the newest `STOP_LOG_MAX` = 60); at a delivery's end orderRow runs `stopWaitsOf`: the same rule (`STOP_NEAR_MS` = 120 s before the end is the door; another order's end, `stopEnds`, or within SAME_SPOT_M of another held order's pickup pin or of one of this order's GPS-visited pins, refuses a stop; a stop under way at the Took counts from it), writes `stop: {from, s}` on the record's unvisited pickup — two times, no position — and `storeStopHeard` keeps the wait in store-waits.json, `how: 'stop'`, under the card's store name and the cell of the CAR'S stop, one wait per stop. storeWaitsOut adds `stops` and `worstMin`; the places report's Store waits tab shows "worst wait" and "from the stop pattern", the Restaurants tab the worst after the median. Never an approximate point: the stop is the car's fixes, the name the card's. CHOSEN, NOT MEASURED: 120 s (the owner's "2 min"), 50 m, the door's 120 s. Checks: tools/test_shift_report.py 252 → 267 ('[stop waits]', an invented evening: a 90 s light not a store, the door not a store, a stop at another order's pinned pickup skipped, a batch's two stops in order, no stop no wait and said why, per store n/visits/stops/median/worst, the share, the cost, the text, no name in the JSON, the record's stop with no log), rpi/test_server.py ('[stop waits]': an unpinned pickup's record carries the stop and no place; the store's wait kept `how: 'stop'`, the door's stop none; a second, and storeWaitsOut's `stops` 2 and worst), tests/placesreport.test.js 366 → 369. Open: a two-minute stop on the way (a long light, a drive-through queue) is taken for the store and a store waited at under two minutes is unmeasured; the live rule cannot see another order's pinned pickup that was never visited unless its pin is held; not replayed against the 7 Nov GPS log, which this container does not hold.

**The card's store note said every hour's waits from two visits, so an evening that ran long said nothing different (the owner, 7 Nov 2026: "tonight seemed worse than usual with long wait times for many restaurants").** Checked against Settled first: "Do not re-time an offer at a pace" refuses any change to an offer's $/hr, verdict or range by an expected time, and the 20 Oct decision allows a store's median wait in the on-time hint only; neither forbids a note that moves nothing, which is what the 22 Oct note already was. So: server.js `storeWaitNote(name, pin, now)` — the stores storeWaitFor would read (its answer is the gate: a chain's branch with no pin, or a name at more than one place, says nothing), their waits at a GPS visit AND from the stop pattern (`how: 'stop'`, the entry above), only those whose local time of day is within `STORE_WAIT_HOURS_MS` = 2 h of now's either way round midnight, at least `STORE_WAIT_NOTE_MIN` = 3 of them, the median in whole minutes (at least 1). The reading carries `storeWait: {n, usualMin}` in place of `{n, avgMin}`, and live.html waitNote says "usually ~12 min wait (n=5) ·" where "waited ~4 min avg (3) ·" was, the store's own name being the pickup right after it on the line. The $/hr, the verdict, the target, the state and the range are the reading's own (checked); the on-time hint still reads storeWaitFor's median over the newest ten, all hours, as before. CHOSEN, NOT MEASURED: two hours, three waits; STORE_WAITS_KEEP stays 10 per store, so a store visited mostly at lunch may hold few evening waits. Checks: rpi/test_server.py ('[store waits]': two visits say nothing now, three say `{n: 3, usualMin: 3}` with the state, $/hr and target the reading's; after a restart; the same three shifted six hours say nothing; '[stop waits]': three stop-pattern waits make the note; the on-time fixture's waits stamped this hour, `{n: 3, usualMin: 1}`), rpi/test_dashboard.py ("usually ~4 min wait (n=3) ·" after the same-store note, nothing else moved, two waits nothing, ~1 min alone), rpi/test_layout.py ("usually ~12 min wait (n=10) ·" whole on the address line at 1024x600 and 800x480 in both pictures; on the 3.5" hat put away with the line, as before). Open: as the 22 Oct entry's — the hat drops it with the address line, and the history is per rig.

**A Drop pressed early to keep the stacking honest lost the delivery's real end (the owner, 29 Oct 2026: "I do drop deliveries early to avoid it computing the value for incoming deliveries that won't be stacked onto the order I am running, could it let me drop it so the computing is treated normally but track the GPS points?" — then "Go ahead and build it, fast track to experimental").** A press of Drop or the chooser's put-down is unchanged for everything that computes: the order leaves the list, the stack line and advice weigh the next card alone, the drop row is putDown's as before (`by` absent or 'chooser'), ↶ Undo is offered. What is added (server.js finishWatch, "finishing a dropped order") is a background watch, never in the list: the order's end and its window, kept in finishing.json beside the journal (holding.json's write: temporary and rename, synchronous, only when a watch opens, moves, finishes or is forgotten; read back at boot after the list), stepped on every heartbeat from the same fixes the GPS drop counts (countableFix). It ends with one row, `{v: 1, kind: 'finished', at, id, seq, holdId, how, dropAt}` (ids and times only; `seq` = `at`, the stop's start; `dropAt` the drop row's `at`), and nothing else — no panel word, no bar control (Settled: no seventh), no verdict or advice, no GPS drop of an order in the car, nothing pressed on the phone. `how`: 'door' — a door-level pin the GPS drop would arm on (not beside a pickup, one customer), arrived at by stepAt, the GPS drop's own rule (ARRIVE_M + error capped at 25, GPS_DWELL_MS, GAP_MS); 'area' — no pin, an approximate endArea: the first stop (every fix within the arrive radius of its first, for the dwell, no silence over GAP_MS) whose first fix is within FINISH_AREA_M (150 m) of the area, or half its spread where larger, capped at FINISH_AREA_CAP_M (400 m); 'stop' — no end: the first such stop once the car has been FINISH_MOVE_MI (0.2 mi) from the last good fix at the press (or the first after it), the weakest, said as such by every reader. Window: holdEnds (card minutes × 1.5 + HOLD_GRACE_MS from the Took); past it no row and the watch is forgotten; a new Took does not end one; at most FINISH_MAX (3), oldest dropped. No watch for an order with no stated minutes or one the GPS had already seen arrive (the press was at the door); setHeld forgets the watch of any order back in the car, which is how ↶ Undo cancels it. Not `kind: 'delivered'`, as proposed: that kind is already the completion screen's row (deliveredArrived), a different shape. Readers: tools/shift_report.py (_finished) ends a Drop/chooser order at the finished row its `dropAt` names, "Drop -> GPS 'door'" ('area', 'stop'), timed and reliable, `finished` on the order and in the JSON; server.js takenRuns gives such a run `by: 'finished-<how>'`, `endedAt` the finish, `pressedAt`/`pressedBy`, counted at the door by cardVsReal (atDoor) and by journal.html's "Card against what it took"; tools/places_report.js counts the three as at the door and real (FINISHED in AT_THE_DOOR and REAL_BY), and its GPS press-timing (timePresses) reads 'drop'/'chooser' only, so it applies to presses with no finished row. Chosen, not measured: 150 m, 400 m, 0.2 mi, 3 watches. No fix speed is on the beat, so "stopped" is the shift report's own stop shape; a gate-refused run resets a stop here (later, never earlier). Experimental, fast lane: no replay against a real shift yet.

**Stopping the phone's GPS waited out its whole join, on every stop the rig made with a phone attached.** `gps.Phone.stop()` set the stop flag and joined the thread for 2 s, while the thread sat in a `recv()` that looks at the flag only when READ_TIMEOUT (5 s) runs out — so every stop with a session open took the full two seconds and left the thread behind it, still reading. That was 2 s of every SIGTERM the rig takes and 44 of test_gps's 50 s. **Now** the session keeps its socket where stop() can reach it, and stop() shuts it (`shutdown(SHUT_RDWR)`, which wakes a blocked recv where close does not); the session takes its own end of stream as the stop and leaves no error for the panel, and a stop that lands while connect() is still out is seen before the first recv. test_gps: 49.9 s → 6.0 s on this machine. Checks: test_gps '...and stopping a quiet session is prompt (…s), the thread gone with it', '...and leaves no error behind, our own stop not being the phone's'. With the shutdown taken out of stop() the first fails at 2.0 s.

**The phone's GPS came back slower after every drop in a shift, up to half a minute, because the reconnect count cleared only on a stop.** `gps.Phone._run` set `attempt = 0` after `_session()` returned, and a session returns only on stop(): one that read fixes for hours and then lost the phone (the app's timer, gpsd restarting, a knocked USB lead) raises "the phone closed the connection" exactly as a refused connect does. Measured with a stand-in socket that hands one valid TPV a session and then closes: the waits were 2, 4, 8, 15, 30, 30 s, every session with a fix in it, and even the first retry skipped BACKOFF's 1 s step because the count climbed before it was read. Five drops in a shift and every later one left up to 30 s with no fix, and offers read in that gap were journaled without one. Now `_session` notes when it has passed a fix to take(), `_run` clears the count after any session that did, however it ended, and reads the wait before the count climbs: the retry after a working session is BACKOFF[0] every time, and only sessions with nothing usable in them (refused, or a banner, a mode-1 TPV and a SKY report) climb 1, 2, 4, 8, 15, 30. BACKOFF itself is unchanged. Checks: rpi/test_gps.py 196 -> 200 (a fix-then-close session six times; a phone not there to the ceiling; fix-less lines; a fix after two refusals starts over), driven by a stop Event that records each wait instead of spending it; all four fail on the old `_run`, and dropping only the clear on a session that took a fix fails two by name.

**The NucBox's night had no miles and no hours, because the only track of the car lived in gpspipe logs that stay on the Pi (review, Dec 2026, income-gps-drive-tally; AUDITS.md Open, "Miles driven between jobs ... cannot be read off the journal alone").** Checked in the code before building: offer rows carry one fix each, `seen` rows none, order rows the drive's total and no track, and `gps.Phone._moving` decided driving or stopped on every usable fix and kept the answer for the panel alone. So `tools/shift_report.py`'s night in figures, run on the copy, said "no GPS log for the day, so no hours on shift and no GPS miles", and dead miles were known only to the Best tab's `--gps` path on the rig. **Now** `rpi/gps.py` `DriveTally` is fed by `Phone.take()` under its lock, a few additions a fix, no thread and no list: metres between usable fixes while the driving state is on; while it is off, only once the car is `PARKED_STEP` (ECEF_MOVED, the measured 25 m of a parked receiver's wander) from where the miles last stood and with the fix's own Doppler speed at STOPPED_SPEED (1 m/s) or more, so a parked receiver's jitter is not miles (summed fix to fix, five invented parked minutes read 2.6 mi) and a 2 m/s queue creep still is. The speed half came from the package's review: 25 m is a one-sigma bound, not a ceiling, and an hour of seeded parked wander at 10 m a side, every fix usable and its speed 0.1-0.4 m/s, strayed 39-43 m and read 15.0 mi uncorrelated and 2.2 drifting on the distance alone, where the first test's sine never spread past 24 m and could not show it; a fix with no speed (a GGA) falls back to the distance; nothing across a stretch with no usable fix longer than `FIX_SPEAKS_FOR` (DRIVING_HOLD's 10 s), and no step faster than `DRIVE_JUMP` (70 m/s, chosen; the first usable fix after a few frozen seconds can land kilometres off). Each fix speaks for its state (moving, stopped, refused) for at most those 10 s and the rest is no fix, so moving + stopped + no fix always make the window, and close() ends one window and begins the next at the same instant: a second is never counted twice or dropped at the mark. `rpi/scan_pi.py` `DriveRows` reads the `.holding.json` note every 15 s (order_held, unreadable is no order) and on the first pass after each of the wall clock's five-minute marks (asked every pass, so a window no longer runs up to 15 s past :00 into the next hour's block) appends one `kind: 'drive'` row, id `drive-<at>` and seq 1 for the sync's key: `from`, `at`, `miles`, `milesHeld`, and seconds `moving`, `stopped`, `stoppedHeld`, `held`, `noFix` — about 250 bytes, 12 an hour, and no coordinate, place or address, so nothing that draws a map can draw it. A window with no fix at all is not written (a receiver unplugged for a shift would leave a hundred empty rows); a clean stop writes the short last one; a journal that raises or refuses costs the row and one log line, never the loop. Lite keeps no tally and writes no row (`drive tally off (lite)`; rpi/lite.py lists it). Every reader of offers already passed over a `kind` it did not know — server.js's fold (`if (r.kind) return`), sync's offer count, `JR.Journal.last`, shift_report's orders, trends.js, earnings.js, strategy.js, doctor's offer counts — and syncKey carries an unknown kind with an id and a seq. The shift report sums the day's rows (`drive_figures`, a duplicate id once, a row with a figure under nothing left out whole) and takes the night's miles, the share with no order held and the new minutes stopped waiting from them, the hours as well where there is no GPS log, saying whose (`milesFrom`, `hoursFrom`); a drive-tally section prints the same per hour block, and shift.html names the source. Descriptive only: no figure reaches a verdict, a line or a rule (Settled: no $/mile rules, no floors, no re-timing), and nothing per area (no heat map). **Checks:** `rpi/test_gps.py` (parked jitter, an hour of seeded random wander past 25 m at two correlations — 15.0 and 2.2 mi before the speed gate, none after — a creep with and without a speed, a minute's gap, thirty refused seconds, a 3 km jump, a window closed mid-interval adding up to the one, held miles and seconds, a Phone never asked), `rpi/test_scan_pi.py` (rows on the marks, a mark between two reads of the note closing at 143 s rather than 150, the row's whole key set and no coordinate, the silent receiver, both failing journals, resume and the sync's count unmoved), `rpi/test_lite.py` (the seam), `tools/test_shift_report.py` (the invented evening with a tally beside its log and without one, orders, summary and card against actual identical with and without the rows); each tally check fails with its rule taken out. **Open:** the Trends and Best tabs on the NucBox still read no `drive` row; per-hour engaged time and unpaid miles there are the next step, per day and hour block only.

### The phone's scanner

**The MILES cell printed the distance from before the repair.** `scan.html`'s
three figures under the headline exist to be checked against the phone, and
this one took the PARSE's distance while the rate above it, the journal row
this page writes, `live.html`, the Pi's panel and the CSV all take the
verdict's. On a card stating a deadline and no duration the parse never checks
the distance at all — `milesChecked` is `minutes !== null` — so `rate()` is
where a lost decimal is put back, and this cell showed the figure from before
it. The corpus's own $41.11 DoorDash card with `9.8 mi` read as `98 mi`, at
18:57: headline **$127/hr ACCEPT**, PAY $41.11, MIN 18, MILE **98.0**, with
this page's own note directly underneath saying a decimal had been recovered.
Nothing on that screen added up — $41.11 over 18 minutes less $0.30/mi on 98
miles is $39/hr, not $127.

The cell one line above it has taken the verdict's minutes since the billed/
card split, under a comment saying this row exists to be checked against the
phone; this one silently did not. `846c050` fixed the ROW for this exact card
and left the SCREEN two lines away. The fixture builds its deadline from the
browser's own clock, so the card states the same eighteen minutes whenever the
suite runs, and it asserts the preconditions — that the parse leaves this
card's distance unchecked and reads it as 98 — so that a future parser change
making the two figures equal cannot let it pass for the wrong reason.

**A blank settings box stored the default, and saved it.** `bind()` in
`scan.js` answered a half-typed field with `DEFAULTS[key]`, while `ui.js` —
which binds the *same five keys against the same stored object*,
`uberscan.settings.v1` — answers it by keeping what is there, with a comment
saying why. Two answers to one question and only one of them thought about.
Measured on "$12.40 24 min (6.6 mi) trip" at 33c/mile: at the driver's own $40
line the card is a PASS, and backspacing the target box turned it into an
ACCEPT and left $25 in the store, so the line they never chose was still there
for the next card. A blanked *cost* box is quieter and worse — the deduction is
simply dropped, $41.99/hr reads $50.45/hr, and `uncosted` stays false so the
"this rate is a ceiling" notice never appears. `scan.js` now ships `ui.js`'s
rule; `DEFAULTS` backs `load()` only, which is the job it should have had.

**The phone wrote the journal's `text` column under a different rule from the
rig.** `rpi/journal.py` stores the reading the reader gave — line breaks and
all — capped at `TEXT_KEPT = 600`. `journal-client.js` stored the *flattened*
form with no cap, into the same column of the same append-only file.
Flattening is irreversible and `journal.html` renders that column inside a
`<pre>`, so rig rows showed the card and phone rows showed one run-on line;
`server.js`'s CSV says of it "It is what the reader read, line breaks and all",
which was false for every phone row. Measured: a frame whose crop took in the
screen behind the card ran to 2,639 characters, of which the rig stores 600 and
the phone stored all of them. Re-parsing either form gives identical results in
every field but `rawText` itself, so storing raw costs nothing. `TEXT_KEPT` is
now a second copy of one number — normally refused here, but the two ends
cannot import from each other and the alternative was no cap at all;
`rpi/test_lint.py` holds them in step.

**`row.cardMinutes` was the `minutes` expression character for character.** No
input could make the two differ, `journal.html` contains no occurrence of it,
and the comment above it said `journal.html` printed "one or the other off
this" — it reads `fromDeadline`. `rpi/journal.py` folds `cardMinutes` into
`minutes` and writes no such key, so the two writers of one file disagreed
about its shape. Removed from the stored row. **On the READING payload the
distinction is real and must stay** — `scan_pi.emit()` sends both as different
claims and they diverge on every deadline card. That half of the filed finding
is refuted; see Settled.

**The unsent queue had no ceiling and swallowed every storage failure, so
offers stopped being saved and the phone went on buzzing.** `journal-client.js`
saved the queue with `try { localStorage.setItem(...) } catch (e) {}` and
`keep()` handed the row back regardless, so the caller could not tell a row
that was kept from one that was not. `scan.js` buzzed and showed the verdict
either way; `ui.js` read `.id` off the return and **threw inside `logOffer`**,
where nothing catches — so on the keypad the press did nothing at all: no
history entry, no buzz, no toast, the typed figures still on the keys.
Measured against the owner's own week rather than argued: a stored row is 831
bytes of JSON at the mean and 987 at the ninetieth (1,166 offers put through
`row()` one at a time), so at Chrome's 5MB — charged in UTF-16, as it charges
it — four passes of that week put 4,664 offers to `keep()`, it said yes to all
4,664, **3,265 landed and 1,399 went nowhere**, and from row 3,266 onward every
offer was lost, permanently, until a rig answered. Now: a `QUEUE_CAP` of 1,000
— six days of that week's heaviest scanning with a rig never once reachable —
shedding oldest-first and counting what it shed and through what time; `save()`
reports instead of swallowing; a refused write sheds *nothing*, because it
never landed, so the rows already queued are exactly where they were and only
the row in hand is lost. `keep()` returns null for that row, `scan.js` leads
its status line with it the way `live.html` leads its notes with `notSaving`,
and the keypad marks the entry "not in the journal" rather than letting it read
like one that is merely waiting. The backlog itself is named too — "N offers
waiting — the rig has not answered" — which is the only one of the three a
driver can still act on, and it appears long before either ceiling.

**...and the line that reported it gave advice that went stale, and hid the one
part a driver could act on.** Found by re-reading the commit above with the
same lens it was written with. `queueNote` was three early returns in
severity order, and `trouble()` never clears — rows that went nowhere do not
come back when the rig does. So the dropped line, which ended "the queue is
full, find the rig", stayed on the glass after the rig answered and the queue
drained (the fifth fault class), and because it returned early it **masked**
the live backlog for the rest of the page's life. Those two are the same
moment, not alternatives: the ceiling only bites after the rig has been out of
reach long enough to fill a thousand-row queue, so the state that produces a
drop is exactly the state where "N waiting — the rig has not answered" is the
line worth reading. Now the permanent facts are stated as facts with no advice
attached, and the actionable line is added to them rather than returned instead
of them. Checked through the page's own render on the real status line, and the
three mutations — the stale advice back, only the first clause shown, the
backlog clause silenced — each fail a named check.

**The box note went stale in both directions, and the worse one was unfiled.**
`setAdjusting()` writes its sentence only at the instant adjust mode is
entered, and the whole-frame checkbox is the one control that can falsify it
afterwards. Ticking it left "drag the box onto the card" over a box whose drag
handler returns immediately — annoying and visibly inert. **Unticking** it left
"the box is not used" standing while `sourceRect()` had just started cropping
every read to that box: the driver is told the crop is off while the crop
decides whether anything is read at all. One line, `setAdjusting(adjusting())`
in the change handler.

**The phone and the keypad priced a mile at nothing, and called 182 of the
week's offers a green ACCEPT that the rig would not have.** `rpi/calibrate.py`
states the distinction where the answer lives: `offer_parser.DEFAULT_SETTINGS`
has `costPerMile` 0 and means *"nobody has told me what this car costs, so do
not invent a deduction"*; `SEED_SETTINGS` is the other question, *"what should
a driver start from"*, and says 0.30. That file already records the two being
confused once — "written out by hand in three places, one of which was a
diagnostic that hardcoded 0.30 while the parser it was diagnosing used 0" —
and `ui.js` and `scan.js` were the fourth and fifth. Both took the parser's
refusal as the driver's starting line.

Measured on the owner's week, every row of which the rig scored at 0.30 and
re-scored at 0: **182 of 1,157 offers (15.7%) come out a green ACCEPT the rig
would not have shown green, at a median $6.80/hr overstatement**, and 202 more
soften from PASS to CLOSE CALL. A third of the week reads more favourably on a
phone than it does in the car — a wrong number on a screen the driver acts on,
on the two surfaces that have no calibrate step to correct them.

Both now seed from 0.30. The three are held together in `rpi/test_lint.py`,
which also asserts the parser's own 0 is still 0: it is not a stale copy of the
seed, it is the other answer, and an edit making all four agree would delete
the distinction. All four drift directions were mutated and each killed a
named check. A driver who genuinely pays nothing to drive a mile still sets it
to zero, and `ui.js` already relabels "net pay" to "trip pay" when they do.

**One read's whole dollar, printed with neither cents nor label, was priced on
the phone (16596d3's Open: "the phone's scanner (scan.js) reads single frames
and has no pair to wait for").** The Pi holds such a figure off its panel
until a second frame agrees (`scan_pi.unsure_payout`); `scan.js` painted
every complete read as it came, so the UberX glare frame's text — `$ 5 eee at
MRCS RE IN 8`, $5.00 for a $16.05 card, one sensor seed of five — put "PASS ?",
$5.00 and a rate over 23 minutes on the glass for a read. It never locked
(the read after did not agree), so it reached neither the buzz nor the
journal. The lock's own count is the agreement: `payHeld` holds a read's
payout when it is printed neither to the cent nor with its label or star
(`OfferParser.payIsPrinted`, asked of the read's text in `readOnce`) and
`agree` is under AGREE_TO_LOCK. Held is shown, never hidden: no payout and no
verdict, the card's minutes and miles still there, CONFIRMING THE PAY where
POINT AT THE OFFER would stand, and the note "Pay read without its cents or
its label — waiting for a second read to agree." A photo, which has no read
after it, holds it the same way and neither locks nor records it; another
photo is another read. Agreement, the lock and the journal are otherwise
untouched, and the harness's `consider(parsed)` with no text is not asked.
Checks: test_scanjs +9 (the glare text through `consider` with its text: held,
"--", the label and the note; the card's next read shown at $16.05; `$19 |
Guaranteed` held one read, then shown and locked when the next agrees; `$7
Guaranteed` and `$14 incl. tips` shown off one read; no text, not held).
Open: a photo of a whole-dollar card with a mark before its label (`$19 |
Guaranteed`) is never priced by Photo, as two photos do not agree with each
other; and the photo's hold is driven by no check (no rendered card reads
unprinted through the browser's reader to drive it with).

### The keypad

**The "storage that will not answer" block was never run with storage off.**
`rpi/test_keypad.py` installed a throwing `localStorage` with `page.evaluate`
and then ran `page.reload()` underneath it — and a reload is a new realm, so
the property defined on the old `window` went with it. Every check in that
block had been running against a perfectly ordinary store since it was
written. Proved rather than asserted: with `ui.js`'s settings guard removed —
a change that makes the keypad show `--` instead of `$30.0` and throw on load
— the old harness passed all 92 checks. `addInitScript` runs before each
document instead, which is the moment that matters, because `loadSettings`,
`loadHistory` and `restoreDraft` all read at import. The block now reports
`storageReallyOff` as its first check, so the harness says whether it is doing
what its name claims, and the same mutation now fails three checks. This is
the project's sixth fault class — a check that cannot fail — found in the one
place that is meant to catch the others.

**The keypad keeps a private shadow of a queue it shares with the phone
scanner, so its count goes permanently wrong.** `ui.js` stores a per-row `sent`
boolean, and the only thing that can ever set it true is this page's own flush.
The queue it shadows — `uberscan.unsent.v1` — is shared with `scan.js`, which
empties it on every lock and on page open. So: log an offer with the rig out of
reach, tap 📷 Camera once the rig is back, come back to the keypad. The row is
in the journal; the keypad still says "kept here only", across reloads, for
ever. Then it becomes a wrong number — the toast counts every row with
`sent === false`, so it inflates monotonically. Measured: **"3 kept on this
phone — the rig did not answer"** with exactly one row genuinely on the queue.

The direction is conservative, and the cost is that the page's only report of
whether the irreplaceable record is complete saturates and stops meaning
anything. `JournalClient.pending(id)` already answers this correctly, is
exported, and has zero callers repo-wide.

Not built: attacked, and the proposed cure has a correctness regression in the
dangerous direction. Reconciling on "absent from the queue" also marks a row
sent that `keep()` never stored because storage was refused — the storage-off
case under Open. It needs a `queued` flag recorded at `keep()` time so that row
is never reconciled and goes on saying "kept here only", which is true.

**Every verdict was net of a cost per mile nobody chose.** costPerMile was 0.3 on all 1,166 rows of the real week. That is the factory seed, set in rpi/config.json and read once at startup. Measured with rate() over week.csv, which reproduces the rig's 106 recorded greens, the week at $0.00/0.15/0.30/0.45/0.70 a mile has 290/181/106/78/52 green cards and 146.6/88.7/46.0/31.4/21.5 green job-hours. The fix is `/api/settings` in `server.js`, which takes costPerMile and no other key. It writes through the handoff dir under partName(). `rpi/scan_pi.py` takes the request in the loop (settings_requested), mutates cfg['settings'] in place, saves the file, re-reads the card on the phone, and reports the figure on the stream. GET answers from that report. SCANNER=0 answers scanner:false, and a POST there gets 409. Traps: the block also holds keepPlaces (whether addresses reach the journal) and pad/secondsPerItem (every stored rate), so the route and the reader both whitelist the KEY. PL.Scanner's startup settings copy fed only a rate digest() overwrote, so it was deleted, not guarded. The scanner stays the only writer of config.json. The taker claims the request by rename: read-then-clear deleted a second POST that landed in between. The keypad says the scanner is not running rather than promising a next reading. Checks: test_server, test_loop, test_pipeline, test_scan_pi ('...taken next, not deleted unread'), test_keypad, test_lint.

**The keypad's Targets sheet did not say whose settings it changes, then said it twice.** The panel puts ⌨ Type one press from the verdict. A target typed on the sheet moved the keypad's colours and nothing the panel said. A sentence at the top of the sheet in `index.html` (#settingsWhere) now says it changes this browser only, with cost per mile the one exception. The bottom note's 'Settings and history stay on this phone' was a second answer on the same sheet, and false after cost per mile could reach the rig. It now speaks about history only, and README.md's Targets paragraph was corrected to match. Checks: test_keypad '...and no other line on the sheet says where the settings go', test_lint '...which does not say the settings stay on the phone while the keypad sends cost per mile to the rig'.

**Rows from the keypad and the phone's scanner refused by a server with SYNC_TOKEN set were reported as the rig not answering (b71405d; the review of the pages, Dec 2026).** journal-client.js `flush` posts to /api/journal/ingest with no x-sync-token, and must not carry one (a token in a page is a token for anyone who opens it); ingest answers 403 where SYNC_TOKEN is set, and flush took that as a server out of reach — `landed = false`, the scanner's line "N offers waiting — the rig has not answered", the keypad's toast "the rig did not answer" — while every flush was answered, the rows waiting until QUEUE_CAP shed them. A 403 now resolves `{ ok: false, sent: [], refused: true }`, sets `refusedByServer()` (reachable() true: it was reached), and the rows stay queued; the scanner says "waiting — the server refused this page's rows (sync token is set)" and the keypad toasts the same, rig seen before or not. Whether a server with a token takes browser rows is left to the owner. Checks: rpi/test_scanjs.py +3 (the answer, the row still queued, the line), rpi/test_keypad.py +2 (the toast, the entry queued), each against a stubbed 403. The review of b71405d: a static host that answers a POST to a missing path with 403 (S3 and its kind) would have said "sync token is set" after every LOG, past the keypad's rig-seen gate, about a token that does not exist there; a 403 is a refusal now only in the server's own words (`{ ok: false, error: 'bad token' }`), any other a rig not found, and the chained second flight carries `refused` through. rpi/test_scanjs.py +1 (a text/plain 403: not reached, not refused).

### The service worker

**The background refresh is fired and forgotten.** Both cache writes happen
outside the fetch event's lifetime, so the line that makes "the entry replaced"
true was never guaranteed to run. Real but small: a lost refresh costs one more
stale load, and the next open with a live worker replaces the entry. The
three-line fix (`e.waitUntil(fresh)` inside the `caches.match` callback) is
correct; the severity claims around it were not — it is not "fails every time
on a bad link", and the trigger is the browser process being killed under
memory pressure, not swiping away from the app.

**One reload of the panel after a deploy fetched the whole shell once for every changed file it loaded: 92 requests and 9.7 MB through the worker (the review of the pages, Nov 2026).** `keepShell` compared each shell file the network answered with the cached copy and, on a difference, ran `c.addAll(ASSETS)` — once per file. A deploy that touched live.html, map-view.js, card-words.js and styles.css, the four the panel loads, had all four see themselves differ before the first refresh had landed, so one reload fetched live.html five times (the reviewer's script: the worker in control, a 4-file deploy appended to a served copy, one reload). On a phone on the hotspot that is the data plan. Fixed in sw.js: `refreshShell` keeps one refresh in flight, and `wholeShell` makes a file that finds one running wait for it and ask the cache again; only a copy that still differs — a deploy that landed while that refresh was half way — starts or joins one more. One, not a loop: a server whose answer changed on every request would otherwise refresh the shell for ever. Measured the same way: 92 requests, 9,697 kB, live.html fetched ×5 before; 28, 3,403 kB, ×2 after; a reload with nothing changed is 4 requests either way. Check: rpi/test_scanjs.py '[two builds] build D ...', a reload of the panel over a build that changed those four files, counting at its server the fetches of scan.js — a shell file the panel never loads, so only a refresh asks for it: 1. Mutation: keepShell's own `c.addAll(ASSETS)` put back — the check fails, 4 refreshes for the one reload.

**trends.js and earnings.js were never in the offline shell, though journal.html loads both.** The page writes their script tags itself (`needTrends`, and the paid-range box), so the check that every .html is in ASSETS never saw them: offline the trend figures, the offers CSV and the paid-range box had nothing to run, and online a cached journal.html could be paired with whatever trends.js the cache last kept — the two-build mismatch the shell is kept as one build to prevent. Both are in ASSETS now (SHELL v55). rpi/test_scanjs.py reads every page's `<script src>`, stylesheet `<link>` and `s.src = '...'` — the CDN's Leaflet and `vendor/` excepted, both out of the shell on purpose — and asks that each is listed: before the change exactly two failed, earnings.js and trends.js; none after.

**`live.html?route`, the phone's address for the panel, opened offline as "this page is not saved" with live.html in the cache (the review of the pages, round 2).** `keepShell` stores no query and the fallback's plain `caches.match` compares the whole URL, so live.html was found and live.html?route (README's address over the VPN, the ⤳ Route links) was not; online too whenever the rig took over `SHELL_WAIT_MS`. A navigation is now matched with `ignoreSearch`, so the cached page opens under its own address and reads its query (`ROUTE_VIEW`); any other request keeps the exact match. SHELL stays v56: the cache's contents did not change. Check: tests/sw.test.js (new, 11), the real sw.js in Chromium against a plain file server: offline, live.html?route and journal.html?x=1 open as themselves; a page never cached is still the notice; a script under an unknown query is still refused; a rig held past the wait is answered from the cache. The plain match fails three; `ignoreSearch` for every request fails the script check.

### The aiming

**`FULL_FOV_MODES` had a second copy that nothing read, and a card-height floor
was argued for with a number the code has never used.** Two documentation
faults in the files that decide where the camera points.

  - **A dead second table.** `rpi/scan_pi.py` carried its own `FULL_FOV_MODES`
    with a paragraph explaining that the IMX519's two smaller modes are
    *cropped* out of the sensor rather than scaled down. Nothing read it —
    `start_camera` takes `main_size` straight from the config and never checks
    it against the table, and no test mentions it — so it stated a rule the
    file it sat in does not apply, with no caller to make the two observably
    drift. Deleted; the live one is `rpi/calibrate.py`'s, which `--mode` is
    chosen from.

  - **The comment justifying the card-height floor named 350px.** The constant
    beside it is 380, the refusal `rpi/calibrate.py` prints says "below about
    380 px", `rpi/README.md` says 380 and `rpi/test_calibrate.py` pins 380 — so
    the one drifted copy was the comment that exists to justify the constant.
    It also argued that refusing anywhere between its two numbers "would be
    enforcing a preference as though it were a limit", beside code that refuses
    below 380, which is inside that range. A reader tuning this floor was being
    argued at with a number nothing has ever used.

**The preflight answered "can this rig focus?" from every tuning directory on
the machine, while the loader only ever reads this pipeline's.** `tuning_report`
searches all three ISP directories on purpose — its comment says so and
`rpi/test_camera.py` pins it — because "there is an autofocus tuning here and it
is for the wrong ISP" is exactly the diagnosis somebody needs. `rpi/doctor.py` then
built the VERDICT out of that listing: `usable = [t for t in tunings if t[1]]`
over every directory. On a Pi 4 with an autofocus tuning under `rpi/pisp/` and
none under `rpi/vc4/` it printed `ok  autofocus available` and ended **All
good.** over a lens libcamera will never move.

That state is not hypothetical: `camera.tuning_dirs()`'s own docstring records
this machine having been in it — "the search fell through to pisp looking for
autofocus and found it there", and handing a pisp tuning to vc4 registers no
cameras at all. The rig's own answer for the identical machine is
`supported: False`, which the autopilot speaks as "no working autofocus" and the
scan loop prints as "focus not settable". And the fix line — the one instruction
that repairs it — is printed only on a failure, so it was withheld precisely
when it was needed.

`camera.focus_answer` is now the single rule, the restricted search plus the
`UBERSCAN_TUNING` override, and both `start_camera` and the preflight ask it.
A stranded file is named as one rather than counted as missing, and the listing
still shows it, marked `(not loaded here)`. The tuning root is overridable
through `UBERSCAN_IPA_ROOT` for the same reason `UBERSCAN_SYNC_TIMER` is: a
branch that can only be exercised on a machine with tuning files installed is a
branch nothing runs until it is wrong again.

**A guard against a stuck outline was written, commented, and placed one line
too late — so it never ran.** `rpi/track.py`'s miss branch called
`_forget_stall()` unconditionally, and that nulls `_off_since` itself, so the
`if self.misses >= LOST_AFTER` guard under it could never do anything. The
comment above the guard already described the behaviour it was meant to have.
Proved rather than argued: with the guard's body deleted outright, all 138
tracker checks still passed.

What it cost, driving the real tracker against the real detector on the
re-seated-phone frame the suite already uses — the phone put back a quarter
further away, so `same_size` refuses the real screen for ever and the corners
freeze:

| one blank check every | reported "corners stuck" at |
|---|---|
| never | 5.5s |
| 30s | 5.5s |
| 10s | 5.5s |
| **5s** | **never** |
| **2s** | **never** |

A blank check is the ordinary case: a hand reaching to tap Accept, a frame
caught mid-redraw, a screen washed out in daylight — and that last one is the
very state the "outline stuck" message blames, so the condition that sticks the
corners is the condition that blanks the detector. Meanwhile `misses` returns to
0 on the next hit, so `lost` stays false and the corners never move, so `drift`
and `wander` are 0.0: the health line prints "corners held, 0px from
calibration" for the whole shift while the crop is on a rectangle that is not
the card. Every number downstream is then read off the wrong pixels.

**A re-seated phone was forgotten at every restart: the size a recovery adopted
lived only in memory (the codebase review, Dec 2026).** `rpi/track.py`
`QuadTracker` set `self.adopted = self.calibrated.copy()` on every construction,
and `rpi/scan_pi.py` saved `trackedQuad` but never the size. So after the
re-baseline or the centre rule took a phone put back at 0.72x, the next start —
every boot, every autoupdate, every crash restart — judged it against the old
calibration again, and the first bump of the shift past a nudge left the corners
on the old rectangle until RECOVER_AFTER (30 s) fired once more. The
re-baseline's own log line said so: "or the next start will be stuck again".
Measured in `rpi/test_track.py` on the suite's re-seated phone (0.7x), restarted
and then nudged 25 px: after eight checks the corners were 26.1 px off it without
the saved size (stuck, nothing moved) and 5.2 px with it.

Fixed by keeping the size beside the position. `QuadTracker` takes an optional
`adopted=`; `adopted_record()` gives the size and the calibration it was adopted
against, which the scan loop puts in config.json as `quadAdopted` and
`quadAdoptedFor` when a recovery moves it (saved with `trackedQuad`, which that
jump always makes due). At start-up `adopted_to_resume` hands it back only when
`quadAdoptedFor` matches the `quad` on disk to half a pixel, so a recalibration
or a Set box since makes it not match and it is ignored — calibrate.py,
autopilot.py and cropbox.py did not have to learn the key. Missing, malformed or
non-finite values are refused, which is the old behaviour. Shape and `wander`
still answer to the calibration, so a stale size cannot let an Accept bar in.
The start-up log says when a remembered size is in use; the re-baseline line no
longer predicts a stuck restart. Checks: rpi/test_track.py 138 → 147 (the record
round-trips through JSON and is resumed; without it a restart refuses the
nudged phone and with it follows it; the calibration untouched; refused against
a changed calibration, with either half missing, three malformed values; no
`adopted=` starts from the calibration). With `adopted=` ignored the resume and
the follow checks fail. Those hold the pieces, not the carrying, and a review
found every suite green with both scan_pi.py hunks reverted; so
rpi/test_loop.py now drives the real main() and the real tracker over a
calibration at 0.6x and off-centre, which the centre rule re-locks in a couple
of checks, and asks config.json for `quadAdopted` (the screen, not the
calibration) and `quadAdoptedFor` (the `quad` on disk, to float32 rounding),
then starts main() again on that file and asks the tracker it built for the
size, and once more with `quad` moved 40 px and finds it ignored, with no
start-up line. With the hunks reverted four of the seven fail; with only the
centre rule's count dropped from the write, the same four. Left as it was: a phone put back in its ORIGINAL seat
after a remembered re-seat is now the one refused until a recovery, the same 30 s
or a couple of checks on the centre, until the box is redrawn.

### The camera

**The rig read once in 9.4 days, with the heartbeat beating and the panel saying
"scanner reading". The panel now says when the camera cannot see, and it says
only what the rig knows.** The scanner keeps one settled word for what the
camera can see: `seeing`, `stalled` or `dark`. That word reaches the driver five
ways:
- on the heartbeat, as `blind`;
- in the journal, as `camera` up rows;
- in the verdict's place on the panel: red, a dashed border, ⚠, and never PASS;
- as a red connection dot beside "scanner running, cannot see";
- in doctor's "the camera can see".

Once the panel has been told of a stall, the scanner goes quiet so that
server.js's silence watchdog restarts it. It does this at most once in ten
minutes (`STALL_AGAIN`, kept as a `.stalled` note in the handoff directory). A
stall inside those ten minutes stays up and keeps beating the word. Each stall
in a run is judged afresh, and only a stall ever leaves the note. Nothing is
read off a frozen picture: a frozen card re-read on the verify beat had kept the
watchdog from ever firing.

*Stalled* means a preview frame that is byte-identical to one of the last eight
frames. A frame with no pixel strictly between its lowest and highest value
does not count. The watch keeps eight because the camera cycles four buffers and
a read's extra capture never reaches it. Measured on a fake camera handing back
its four buffers in turn, three runs each:
- one frame kept, or four: never called stalled in 12.5 s;
- eight kept: called stalled at 6.8-7.1 s.

The premise that a working sensor never repeats a frame comes from testcards'
noise model, not from the IMX519. So every repeat is counted, on the health line
("N frames since start the same picture as one of the 8 before it — none, if the
sensor model the stall watch rests on holds for this camera") and on every
`seen` row (`repeats`). The suites' fake cameras had handed over the same bytes
1,199 times in 1,200, so they had been modelling a stalled camera all along.
They now flip a different half of the pixels on every capture; with only two
patterns taken in turn, a still card was called stalled at 7.3-7.6 s.

*Dark* is AutoGain's `lit` (the box's 90th percentile against LIT_ENOUGH, which
is 20) staying false for a minute on a hand-drawn box. Its first wording,
NOTHING IN VIEW / "put the phone in the mount", told a driver whose phone was
lit in the mount that it was not there. Its second, TOO DARK TO SEE / "No lit
screen the rig can see in its box", was still more than the rig knows. It is now
**TOO DARK TO BE SURE**, with the line "The rig may miss an offer arriving in a
box this dark — check the phone is in the mount with its screen on, and turn its
brightness up."

Measured on testcards' Uber card in a cabin reading 2, the motion gate's score
for a card arriving, against the 6.0 it needs (eight noise draws per level,
spread 0.02 at most):

| mode | box reading → gate score (draws noticed) |
|---|---|
| dark | 13 → 5.52 (0/8) |
| dark | 14 → 5.72 (0/8) or 6.04 (8/8), depending on the brightness behind the reading |
| dark | 15 → 6.27 (8/8); 19 → 7.90 (8/8) |
| light | 18 → 2.23 (0/8); 53 → 5.72 (0/8); 56 → 6.03 (8/8) |

The reading cannot tell dark mode from light mode, and under LIT_ENOUGH the gain
is held. So the most the rig can say is that it cannot be sure of seeing a card
arrive.

CAMERA STALLED said "The rig restarts it" even while it was sitting a stall out.
Its line now reads "The rig restarts it at most once in ten minutes; if this
stays or keeps coming back, reseat its cable."

Found on the way:
- The check "...and never as too dim" read the wire key `tooDim` off the loop's
  arguments, where it never appears, and it started the gain at 1.5. Both had to
  change before the check could fail.
- A box of pure black kept the previous beat's too_dim through an early return.
- `repeats` reached the tally but was dropped by the `seen` row.
- doctor read a dead run's word as current after a power cut that left no stop
  row. It now asks only while an `rpi/scan_pi.py` process is running, and with
  nothing scanning it prints "whether the camera can see — not asked" instead of
  a pass mark beside "the camera can see".
- doctor's age check imported scan_pi inside the journal's try. A failed import
  was reported as "the journal file is whole: FAIL" and skipped "the journal can
  be written". The camera check now has a try of its own.
- The per-stall reset and the rule that only a stall leaves the note had no
  checks; removing either now fails a named check.
- test_loop's runs shared /dev/shm. A stuck read made to leave the note wrote
  /dev/shm/uberscan-stalled while still passing all four of its checks. Every
  run now gets a handoff directory of its own.

72 mutations across the three rounds (31 + 31 + 10), each caught by name.

Merged onto the parser, panel, planner and snaps work, the word met two other
lines of the panel. The line under the verdict had become `noVerdictSaid` (The
panel, below), and under the word it stays empty. The reading it would be said
of is the one before the word, or one off a frozen picture, and "box may cut it
off" would send the driver to ▣ Set box over a camera that cannot see. With the
guard taken out, "...with no line claiming there is no offer, or a box cutting
the pay off, on a screen it cannot see" fails at all three panels, reading
"pay, no time — box may cut it off". The Trip Planner's stops are drawn in the
same between-offers branch the word takes, so the two share the card, and the
stops fold for the word's line as for any notice. At 800x480 and 1024x600 the
line stays whole beside all four stops. On the 3.5" hat's screen picture the
stops go down to their one counting line and the line keeps 93 of 93px. With
the fold switched off, the hat's line kept 47 of 93px in the screen picture
and 26 in the scene one, and "...and its line shows all it says, or the stops
are down to the one line that counts them" failed by name.

Open:
- No frame off the real IMX519 has been measured, so the stall premise rests on
  the `repeats` count from real shifts.
- A lit dark-mode screen reading 15-19, and some reading 14, is called TOO DARK
  TO BE SURE, although the gate would notice a card on it. The line says "may",
  and the word clears at the first read.
- Dark cannot see an empty mount in daylight, and sees nothing at all on a rig
  run with a fixed `--gain`.
- The cv2 `--display` panel and the voice do not say the camera's word.
- On the 3.5" hat's scene picture the line is cut with no stops under it at
  all. It has 130px; the dark line needs 139 and the stalled one 162. The check
  written for the merge found this; the stops did not cause it. The line was
  measured whole in the phone layout only.

**The scan loop asked the same questions several times a frame and built a dict each time to read one answer of it.** `tracker.status()` — a dict, two numpy corner distances — was called up to five times a frame (the updown watch, the tracker check's before and after, lost and stalled, AutoGain's `has_screen`) for its `lost` or `stalled` alone; `handoff._dir()` was answered about eight times a frame, two for every `path()`, four for every `candidates()`, across the 📷 Snap, ⌖ Dropoff, keypad cost and drawn-box polls; and `cropbox.take_request` unlinked both absent request names on every frame. **Now** `QuadTracker.lost` and `.stalled` are properties status() itself reads, so the two cannot answer differently; `handoff.begin_pass()` answers the directory once at the top of each pass and `end_pass()` puts the per-call answer back when the loop ends — still per pass, so a mount that comes up late is seen on the next frame, and nothing outside the loop changes; `take_request` clears only when a request was there. Measured on this x86 box under other work: `status()['lost']` 22-34 µs against 0.07 for `.lost`; the four request polls of one pass 36-45 µs, 27 inside a pass. Small here, and the Pi is several times slower at the same work on every frame. `cropbox.REQUEST_PATH`, which nothing read, is gone. Check: test_track 'the loop's per-frame lost and stalled are status()'s, stuck and then gone'; the rest is held by the suites that drive the loop (test_loop, test_scan_pi, test_handoff, test_cropbox) passing unchanged.

### The clock

**A clock that is merely WRONG passed every guard in the rig, and the driver
found it.** Reported from the seat: "the time stamps are wrong on the offers
page, they show 4am when it is 9pm". Twenty-five offers reached the journal
stamped `1790409639879` onwards — 2026-09-26 08:00:39 UTC — when they were
really read about seven hours earlier, and the offers page rendered that as
4:00 AM in the viewer's own timezone, faithfully. The page was not the fault.
`at` is `int(time.time() * 1000)` off the Pi's own clock, with no timezone or
offset anywhere in the path, so the stored number was simply untrue.

*Nothing had a chance of catching it.* `CLOCK_BELIEVABLE_AFTER` wants only that
the year be 2025 or later; `futureCeiling` in `server.js` allows a whole day of
slack; and the panel shows no wall clock at all, so there was nothing on the rig
to disagree with. Between them they cover a Pi that boots in 1970 and a row
stamped in the year 5138, and they leave the whole space in the middle open.

*The money survived THIS error, and only this size of it.* A duration card
carries its own minutes, so 25 of 25 of these rows rate correctly. A DELIVERY
card takes its minutes from "deliver by 21:40" minus now, and `minutes_until`
wraps a negative gap by 24 hours, so a seven-hour skew turns a 45-minute job into
a seventeen-hour one and `SANE_MINUTES` refuses it. A SMALLER skew is not
refused: 25 to 39 minutes fast turns a $11.52/hr PASS into a confident GO with no
doubt flag, measured below under "doctor.py said a wrong clock". The owner has
declined a guard for it; this entry said the money was safe, and it was not.

*What CAN be seen is the correction, and it is permanent.* The journal is
append-only and written in order by one process, so `at` never goes backwards on
a rig — and NTP fixes a fast clock by stepping it BACKWARDS. That step stays in
the file for ever, and it names both that the clock was wrong and by how much,
months after the shift. `rpi/doctor.py` now reads it: on a replayed journal of 25
rows written seven hours fast followed by 15 written after the step, it reports
**"15 rows stamped before a row written earlier, by up to 7.1 hours"** and says
in the remedy that the file cannot be put right, being append-only, and that it
is the EARLIER rows which carry the wrong time.

Quiet on an ordinary shift, on one row, and on an empty file — and quiet on a
row from before the clock was set, which is a different fault with its own
handling and would otherwise read as a step. Not run on the copy machine, where
a backwards step is ordinary: the sync sends archives oldest-first, so `--all`
into a copy holding newer rows appends older ones after them, legitimately.

Five mutations. Four kill a named check; the fifth — taking the last row's stamp
as the high-water mark instead of the highest seen — is caught by the count of
affected rows rather than by the verdict, because on a journal that runs forwards
the two are the same walk.

*Still open.* The rows already written cannot be corrected, only identified. An
annotation row carrying a measured offset, applied by the fold the way a `mark`
is, would let the pages show the true time without editing history — it is the
shape this project already uses for corrections, and it is not built.

**doctor.py said a wrong clock leaves 'the money protected'. It does not.** Measured on rpi/offer_parser.py at SEED_SETTINGS, with the card $10.86 / 7.4 mi / Deliver by 9:15 PM read at a true 8:30 PM, stepping the clock one minute at a time:
- +0 is 45 min, $11.52/hr PASS
- +21..+24 is CLOSE CALL
- +25..+39 is a confident GO with no doubt (+30: 15 min, $34.56/hr)
- +40..+43 is doubt speed
- +44 is doubt time
- +420 (the seven-hour error that happened) is doubt time

The JS port agrees at +0, +30 and +44. The owner declined a clock guard. doctor finds the backwards step afterwards. The comment now says so, and does not re-argue the decision. advice.js's in-time bullet no longer gives '0 of 836 stated a deadline' as the reason; the count is 0 of 1,166 too. The question is not asked because nothing on record can check it and its minutes come off the clock. Checks: 'doctor.py no longer says a wrong clock leaves the money protected', 'advice.js no longer says a deadline card has nothing to measure against'.

**A tag ticked on the NucBox overnight came back to the rig sixteen hours "early", and doctor blamed the Pi's clock for it, blocking.** sync.py's `pull_notes` fetches the copy's mark, rule, typed and browser rows (`/api/journal/notes`) and posts them to the rig's own `/api/journal/ingest`, which appends each verbatim with its original `at` — after whatever the rig has written since. doctor.py's "stamps run forwards" walk skipped only pre-clock rows and `kind == 'up'`, so a tag made at night and pulled after the next afternoon's first offer counted as NTP stepping the clock back. Measured on an invented journal (ten offers last night, one this afternoon, then a pulled mark, rule, typed and browser row stamped 17 hours ago): **"4 rows stamped before a row written earlier, by up to 16.0 hours"**, FAIL, and "1 blocking problem(s)", with a remedy telling the driver to give the Pi a network before a shift. It stayed until the file rolled, because the whole live file is walked. server.js already stamps order, snap and drop rows at write time for this reason; the pulled notes are the one door that keeps a foreign stamp. **Changed:** the walk now also skips `kind` mark or rule, `typed: true` and `browser: true` — the same four /api/journal/notes selects — before `peak`, so a note cannot raise the bar either. The scanner's own offers are still every one asked. Checks, rpi/test_doctor.py: 'notes pulled back from the copy with older stamps are not a step backwards', '...and add no blocking problem of their own', '...but a scanner offer stamped backwards among them still fails', '...by the offer's step, not the note's'. Taking the skip back out fails three of them. *With it, the GPS's share of the last week* (income-data-coverage-check): doctor parsed the whole live journal twice, once for the torn-line count and again for the stamps, and said nothing about how many offers carried a usable fix, which is what the places report, When & where and Offers around you are worth; a GPS app dead mid-week was found weeks later in a report. The rows are now read once (a stand-in that counts `Journal.rows()` calls: 2 before, 1 after), and a new non-blocking line, "share of offers with a usable fix", counts the scanner's own offers (kindless, not typed, not browser) over the seven days up to the newest of them — not up to now, which on an unset clock or a parked rig is empty — split by gps.usable()'s refusals, e.g. "20 offers, 80% with a usable fix (refused: 10% rough, 5% frozen; 5% with no position)". Figures, not a verdict: "no position" cannot tell a missing GPS from `keepPlaces` off, and a rig with no GPS still reads every card, so the line is marked ok and kept out of the blocking count. Checks: '...counting the scanner's offers in the week only, split by refusal', 'a week of offers with no GPS at all says so, rather than a refusal', 'the journal is parsed once for every check that reads it'; counting typed rows, dropping the week, or reading the rows a second time each fail one.

**The Pi's clock at boot: GPS logs named for a stale minute, their first fixes stamped early, and the NucBox's "since" on the old clock (the owner's 26 Oct shift).** No real-time clock: after a reboot the Pi runs from the time saved at shutdown until NTP answers. The day's logs: `2026-10-26_1415` began at 14:30 (136 fixes, mode 3, stamped 923 s early, then a step), `2026-10-26_1526` at 17:38 (a 7,925 s step at line 30, before any fix), and the reboot's `2026-10-27_0004` at 00:59 (3,285 s, line 30). **Changed:** (a) tools/gpslog_name.py names a new log by gpsd's first fix's own UTC `time` (local minute, the shape shift_report reads), waiting up to two minutes, else by the clock, marked `-unsynced` unless `timedatectl` says NTP set it (a name shift_report reads for every day); rpi/README's gpspipe line uses it. Start.sh is not tracked: a Start.sh that names its log off `date` must be changed on the rig. (b) shift_report.load_fixes (and places_report through it) measures each step of the clock inside a log against the TPVs' own `time` (clock_steps: the stamps moved more than the GPS's clock did, past CLOCK_STEP_S, 60 s: a gpsd stall moves both alike, a receiver's own ~20 s leap-second offset stays under it) and moves every line before the step onto the clock after it, saying how many on the GPS line and in the JSON (`clockSteps`, `restamped`). A step with no GPS time on its far side moves nothing; the lines before such a step on 26 Oct carried no fix. On the 26 Oct `_1415`/`_1329` pair: 1 step, 136 fixes re-stamped; `_1526` and `_0004`: none measurable, no fix lost. (c) server.js nbxNote: a step of the wall clock against the monotonic one between two notes past 60 s moves every service's `since` and `at` by it, and logs it. Checks: tools/test_gpslog_tidy.py '[name]' +7, tools/test_shift_report.py '[clock step]' +6 and '[log name]' +1, rpi/test_server.py '[nucbox health]' +1. Not done: setting the Pi's clock from the GPS (gpsd's SHM into chrony) — the fix the rest of this works round; a system change for the owner.

### The backup

**The backup read one file where the card holds three, and sent a window where
the copy holds nothing.** Two separate holes in the only copy of the one artefact
this project calls irreplaceable, both ending with exit 0, a fresh `.synced`
stamp and `doctor` green. Measured against a real `server.js`:

| what the card held | what `rpi/sync.py` sent | what it said |
|---|---|---|
| 1,200 offers across two rolls | **100** | "sent 100 row(s) … now holds 100", `--all` |
| 905 offers over 90 days, empty copy | **302**, then nothing for ever | "sent 302 … 302 were new", exit 0 |

*The roll.* `rpi/journal.py`'s backstop moves the live file aside at 64MB and keeps
every roll, and nothing in the repository ever read one back — `server.js` stats
`.1`'s mtime and reads nothing. `rows_since` and the shortfall count both saw the
live file alone, so `--all`, whose own help says "send the whole journal", sent
the tail of it. Both now walk the chain oldest-first.

*And the roll is a season, not a lifetime.* `rpi/sync.py`'s docstring says "about
19MB a year" while `rpi/journal.py`'s own `last()` says "a year of driving — 40,000
rows, 68MB", which already exceeds the cap: the repository contradicts itself
about whether its own backstop can fire. Replaying the real week's frames through
the real accumulator gives 2.8 rows an offer and 5.7MB a week, so about four rolls
a year — and that is a floor, because the replay writes no `seen`, `screen`,
`pair` or `mark` rows.

*The window could not see across a roll either,* and that is why the count alone
was not enough: every archived row is older than `--days` by construction, so
`settled` saw ten rows against the copy's ten and called it even with fifty in
`.1`. A rolled card now also compares all-time counts, once, and only when it has
actually rolled.

*The empty copy was the other half.* `FIRST_RUN_DAYS` was documented as "what to
send when the far end has nothing, **or** cannot say what it has" and did both,
and the first half was the fault: a copy holding nothing is not a guess to be
bounded, it is a fresh install — the premise of the whole tool, and of the
documented `COPY=` migration that points JOURNAL at a new empty file. It cannot
self-repair either, and structurally: `settled` counts the rig's rows inside the
same window the first tick used, so the rows the window excluded are excluded
from the rig's own side and the two numbers agree. It converges only when the
newest row is hours old — that is, exactly when the rig is not scanning, which is
not when the timer runs.

*A damaged archive warns rather than blocking.* Extending the abort-on-unreadable
rule to the archives has a cost the live file does not: measured, a `.1` that
could not be opened made the first sync send NOTHING and exit 1, so a file
nothing had written to since the spring cost tonight's offers their backup. The
readable rows go, the warning names the file on stderr where `--quiet` cannot
silence it, and `--all` alone reports the failure — because `--all` is the run
that promised all of them.

*Two of the new checks were written wrong first.* One asserted the shortfall
across a roll and failed at 10 rows against 60, which was the fix being
incomplete rather than the check being wrong — the window, not the count. The
other called its fixture an ordinary tick while the copy was empty, so the
first-sync branch read the archives for a good reason and the check failed on its
own premise. Five mutations, five kills.

**A clock behind the stamp clamped the backup's age to zero, so the check could
not fail.** `rpi/doctor.py` measured it as `max(0.0, now - last['at'])` and then
asked `hours < 24`. With this machine's clock at or before the stamp that is
`0.0`, so the line printed `ok  offers backed up off the car   0 min ago, to
http://nuc.lan:8080` — a specific, confident number — over a copy nobody had
reached for days, and `0.0 < 24` is always true, so in that state the check
could not fail at all.

Not a contrived state. By this project's own boot model a Pi has no clock, boots
in 1970 and jumps forward when the network arrives — which is the same
condition, **no network**, under which the backup is most likely to be stale —
and fake-hwclock restoring a pre-shutdown time after the engine cut power does
it too. Measured end to end against a real `rpi/sync.py` run: a four-day-old stamp
reports `96.0 hours` with the clock right and `0 min ago` with the clock five
days behind. Reproduced at six hours, forty days and fifty-five years ahead;
all three printed the same zero.

Every other place here that turns the Pi's clock into a judgement guards it
first — `futureCeiling()` falls back to the fixed ceiling, `todaySummary()`
reports `clockSet`, the scan loop refuses deadlines below `CLOCK_BELIEVABLE_AFTER`,
and `rpi/sync.py` defines that constant and is imported two lines above this —
and this was the only verdict about the one artefact that cannot be
regenerated. It now says it cannot tell, and names the clock, the way the
`last is None` branch above it already handles its own ambiguity. This is the
fourth way the rig has reported a healthy backup it did not have.

**The journal-writability probe created the journal.** The comment said "it
creates nothing that was not there, writes no byte, and asks the filesystem the
exact question the scanner will ask it" — and `open(path, 'a')` creates the file
when it is absent, which is every first run on a fresh rig, the run this
script's own docstring recommends. The claim is load-bearing: it is the
justification for running this probe against the file the project calls
irreplaceable. Worse with `sudo`, which most of the doctor's own fix lines begin
with: the journal is then created root-owned in a user-owned directory and the
scanner, running as the driver, cannot append to it — the preflight causing the
fault it exists to find. The absent case now asks the DIRECTORY, which is the
same question the first row will ask it.

**Two uploads in flight together each appended the whole batch, and the
doubling then hid a real gap from the repair that exists to find it.**
`/api/journal/ingest` is a read-modify-write — read the journal, build the
`seen` set of sync keys from what came back, append what is not in it — with
nothing holding the three steps together. `readWaiters` serialises the READ
and nothing else, and for two overlapping ingests it makes matters *worse*:
they share one read, so they are guaranteed to see the same pre-append
journal. Each finds every key in its batch absent and appends the lot.

*Measured against a real server*, not argued: a 400-row journal, two
simultaneous POSTs of the same 60 rows. Both answered `added: 60, have: 460`.
The file held **520 lines, 460 distinct keys, 60 stored twice** — in the one
file this project calls irreplaceable, with `ok: true` on both replies.

*The second-order harm is the one that costs offers.* `rpi/sync.py`'s
shortfall check compares ROW counts on both sides, not distinct offers. A copy
whose rows are doubled therefore reports roughly twice what it holds, and the
check cannot fire until the copy has lost more than half of everything. A
genuine gap then sits behind the doubling indefinitely, with the ordinary tick
printing success and `doctor` green.

*And the collision needs no contriving.* `rpi/sync.py`'s own stderr tells the
operator to run it by hand with `--all`, describing it as "safe, just slower",
while the installed ten-minute timer keeps ticking. A retry after a dropped
connection can also overlap the request it is retrying.

Fixed with a serial queue around the read-modify-write — a queue rather than a
flag, so a caller cannot forget to wait. Every exit from the handler now goes
through `fail` or `finish` and both release, because the failure mode of a
lock is worse than the bug it fixes: one stranded request would hang every
upload after it. Each early exit was walked separately against a live server —
an empty body, a malformed line, a batch already stored, and a journal that
cannot be read at all — and an ordinary upload still goes through after each.

Four checks in `rpi/test_server.py`, and the lock removed fails three of them
with 80 rows where 50 belong. Two guards inside it cannot be killed by any
test and say so in the code rather than pretending otherwise: the
double-release guard, which no current path reaches, and the `setImmediate`,
which buys latency and not safety.

**That queue was right and was built for one endpoint out of three that needed
it.** `/api/places` does the same read, decide, write on a file two browsers
reach at once, and its own comment says what it was meant to do: "MERGED, never
written over. Two browsers place different days of the same journal, and a POST
that replaced the file would have whichever finished last throw the other's work
away." Measured against the real server — two concurrent POSTs of 600 places and
1, against a seeded 1,325-place file, ten runs:

| outcome | runs |
|---|---|
| `places.json` unparseable, `GET` answering `stored: 0` | 2 |
| one writer's whole batch lost, reply claiming `stored: 1925` over a file of 1,326 | 8 |
| correct | **0** |

The cache is what the Settled entry prices at 1,325 places and about 24 minutes
to rebuild, and the POST that destroyed it answered `ok: true`. With the queue,
ten of ten come out right at 1,926.

*One cure per fault, because two cures hid each other.* Three sites wrote a
fixed `<name>.part` where the crop endpoint appends a pid and a counter, and
`rpi/test_lint.py` had stated that rule in prose since it was written while
checking only that both name shapes are gitignored. Both cures were applied to
both endpoints first, and then neither could be tested: with the queue in place
the shared temporary is unreachable, and with unique names the missing queue
costs nothing the suite can see. So `/api/places` keeps the queue — it is the
lost update that costs the 24 minutes — and `/api/config/backup` keeps only the
unique name, because its read is a "has it changed" test and last-writer-wins is
the right answer there. Reverting either one now fails a named check.

*The rule is enforced rather than described.* `rpi/test_lint.py` reads both
files and asks of every `.part` it finds outside a comment that the line also
builds a name of its own. It failed as written, on two lines of prose inside a
`/* */` block — the check being wrong, not the file — and skips block
continuations now. Four sites, four mutations, four kills.

*What a missed release does here is documented rather than asserted.* The queue's
own comment already says a stranded request would hang every upload after it, and
on this endpoint that is what happens: the suite's second sequential POST hangs
and the file exits non-zero at that line. It is caught, but by a crash rather
than by a named check, so the check that follows the concurrent pair asks
separately whether a later batch is still answered.

**One bad byte put "Offers are NOT being saved" on the driving screen over a
journal that was taking every write, and it never cleared.** `rows()` opens the
journal `'rb'` and decodes one line at a time with `replace`, so a corrupt byte
costs its own line and no other — that is a fix this file already records.
`count()`, ninety lines further down in the same class, opened the same file
with a bare `open()`. The decode then happens strictly inside its loop, one
byte that is not valid UTF-8 raises `UnicodeDecodeError` out of it, the blanket
`except` catches it, and the answer to "how many rows are in this file" is
**0** for a file holding a year of work. The same question, answered two ways,
in one class, drifting by the whole file.

*The half that reached the driver is worse than the count.* That `except` calls
`_complain`, which sets the error `failing()` reports and `live.html` prints as
**"Offers are NOT being saved"** — the one notice this project added so a
driver would know the irreplaceable file had died. `rpi/scan_pi.py` calls `count()`
at startup and reads `failing()` on every heartbeat, so the notice stood from
boot, over a journal in perfect health, and led the note list.

*And it did not clear on a successful append, which is what the code looked
like it promised.* `_error` is cleared only by an append that works — but the
next `count()` raised again and set it straight back. Measured on the five-row
fixture `rpi/test_journal.py` already ships for the sibling bug: `rows()` 3,
`count()` 0, `failing()` set **before and after** a row was written on top.
The notice stood for the rest of the shift and came back on every watchdog
restart.

Fixed by reading it the way `rows()` does. Counting needs no decode at all —
the question is how many lines were written, and a line that will not parse was
still written — so the loop counts non-blank lines in binary and cannot raise
on the file's contents. Four checks added to the fixture that was already
there, and the text-mode open dies to three of them.


**A row from the future stopped the backup dead, and the first fix for it was
set too far out.** `rpi/sync.py` resumes from `newest - 1h`, so one row stamped
ahead of real time makes that floor a moment no real offer ever reaches, and
every offer from that tick on is silently skipped — for ever, because nothing
looks further back. Silent at every step: the shortfall check anchors its own
window to the same poisoned `newest` so both sides agree, the run exits 0, the
`.synced` stamp is refreshed, and doctor reports a backup made minutes ago.

`CLOCK_BELIEVABLE_UNTIL` was added earlier in this session for exactly this and
set at 1 Jan 2100 — which catches the corrupted `1e20` row it was written for
and does **not** catch the common case. `journal-client.js` stamps `at` from the
phone's own `Date.now()`, so a phone a month fast lands a row a month ahead,
seventy years under the ceiling. Measured against the real server: `newest`
came back 45 days in the future. Now bounded by this machine's own clock plus a
day.

**And the guard on that is not decoration.** The ceiling is taken off
`Date.now()`, and this same file runs on a Pi with no RTC that boots in 1970
until NTP arrives. A ceiling off an unset clock puts every row above it and
answers `newest: 0` — measured by the attacker at **606 of 1,225 offers lost**,
silently, in the default configuration with no poison row present. So when the
clock cannot be vouched for it falls back to the fixed ceiling: no better than
before, and no worse. `CLOCK_BELIEVABLE_AFTER` is overridable by env solely so
that branch is reachable from a test — this session has already found one
unreachable guard costing a whole shift.

**Three ways the rig reported a healthy backup it did not have.** A row stamped
past the end of time ended the window for every row behind it; the journal being
unwritable was not checked at all; and the verdict on the off-car backup was
inverted with respect to the danger, so the check passed in exactly the case it
exists for. `a5cbe64`, plus the `CLOCK_BELIEVABLE_UNTIL` clamp in `server.js`.

**The machine holding the only off-car copy was installed by typing a command
into a terminal.** The rig gets a systemd unit and the sync gets a timer; the
receiving end — which holds the one artefact this project calls irreplaceable —
was documented as `SCANNER=0 JOURNAL=… npm start` and the words "that is the
whole install". So the backup ended the moment that machine rebooted, the
terminal closed, or an unattended upgrade restarted something.

*And nothing would have said so.* `far_end()` returns None on a refused
connection and `rpi/sync.py` exits 0, both deliberately, because a car is offline
most of the time and a timer that complains every ten minutes about a normal
condition is a timer nobody reads. Correct for being out of range — and it
means a backup that has simply stopped looks identical from the car, while the
only copy is one SD card in a vehicle.

`rpi/install-service.sh` now takes `COPY=<path>` and writes the same unit with
three lines changed: `SCANNER=0`, `JOURNAL`, and no audio or video groups. One
script and one template rather than two units that drift — the two ends run the
same server, which is the whole reason this works at all. Each of the three is
checked in BOTH directions, because `SCANNER=0` on the rig stops it scanning
just as surely as its absence on the copy machine starts a restart loop against
the missing picamera2. It also makes the journal's directory and hands it over,
which the README told the operator to do by hand: the installer is already
root, and that is the one moment in the install where it is free.

`tools/install-sync.sh`'s own failure text pointed at `SCANNER=0 npm start` and
omitted `JOURNAL` — so an operator following the gate's advice landed the only
backup inside the clone, next to a `git clean`. It names the installer now.

**The journal's size was six unmeasured figures in twenty-one places, and the roll called a season of driving a bug.** Replaying week.csv's 1,166 offers from their own frames through the real OfferAccumulator, rate() and OfferLog.consider gives 3,265 rows, 2.80 rows an offer and 5,718,962 B a week. The busiest day was 2,278,585 B, the 64MB cap is 11.73 weeks, and a year of 52 such weeks is 297MB. The figure lives once, at journal.WEEK_BYTES. rpi/test_lint.py holds 21 quotations of '5.7MB a week' to it, each naming WEEK_BYTES within 300 characters, and refuses the retired yearly, per-shift and year-of-driving wordings. Trap: WEEK_BYTES is a FLOOR (the replay writes no seen, screen, pair or mark rows). The first roll message and doctor's free space both printed it as the rate, and the roll message called 'far fewer weeks' a fault, which is the false alarm again. Both now say 'at most'. Only rolls days apart are a fault: 64MB is 29 of the busiest day. Trap: the 150-265ms parse benchmark was a 20MB file of fifty thousand ~400 B rows, against the real 1,752 B a row. Re-timed with parseLines on 22.4MB / 12,766 real rows: 64-223ms over 48 runs (medians 87-93) on the development container. Not timed on a Pi 4. Rolls a year are 'at least four' (4.43 at the floor) everywhere. Checks: '...and every quotation is WEEK_BYTES' 5.7MB a week', 'no file gives the rolls a year as anything but "at least four"', 'no file gives the fifty-thousand-row benchmark as a real journal's parse', '...without reading fewer weeks than the floor as a fault'.

**A full SD card printed 'the journal can be written' and 'backed up N min ago' as two green lines over a stopped record.** Opening for append allocates nothing, so on a full card the open succeeds and the scanner fails later, at the write (ENOSPC). doctor.py now asks os.statvfs (f_bavail: the scanner is not root) and fails, and blocks, below FREE_WEEKS=4 x WEEK_BYTES = 22.9MB. It prints the free space either way, as 'at most' that many weeks. Trap avoided: no probe byte. This check once created the root-owned journal it was asking about. Trap: a statvfs that raises is not a read-only card, so it gets its own fix line. The fix line never tells the driver to delete the journal or its rolls. Checks: 'a card too small for a month of driving fails the write check' (a real 64kB tmpfs where mountable), 'a full card fails the write check though the journal opens for append' (stubbed statvfs), '...without blaming a read-only card', 'on a 64kB card the journal still opens for append' (this was once a literal True and could not fail).

**Persistent=true on the backup timer did nothing while its comment credited it with catching up missed runs.** systemd.timer(5): Persistent= 'only has an effect on timers configured with OnCalendar='. tools/install-sync.sh writes OnBootSec=2min + OnUnitActiveSec=10min, so OnBootSec is what runs a missed backup two minutes into the next boot. The line is deleted and its comment moved to OnBootSec. A rig installed earlier keeps the inert line until the installer is re-run. Checks: 'the sync timer runs at boot, which is what catches up a missed run', '...and sets no Persistent= on a timer with no OnCalendar= to obey it'.

**The installer's advice for a missing node did nothing, and three values went into the unit bare (rpi/install-service.sh at 1b1d964).** It advised `NODE=/path sudo -E bash $0` and then overwrote NODE. `Environment=JOURNAL=$COPY` was unquoted with its % single: systemd-analyze said "Invalid environment assignment, ignoring: 50%/j.jsonl" and the copy landed in the clone. `ExecStart=$NODE $PROJECT/server.js` split a path with a space. **Now** `NODE="${NODE:-…}"`, every outside value has its % doubled, JOURNAL is quoted, and each ExecStart= path is one quoted word with \, ", % and $ escaped. lite/install.sh calls this script and needed nothing. Check: test_service's block for a NODE given and a path with a space and a %, systemd-analyze verify included; four of its seven checks failed at 1b1d964.

**The rig never said when it stopped, crashed, lost the phone or lost its
GPS.** A rig whose phone GPS app had timed out wrote rows with no position,
exactly like one never given `--gps` (0 of 1,166 week rows carried one); the
server's crash counters reset on every restart; the health line's diagnostics
never left the Pi. The scanner now writes `kind: 'up'` rows on changes only — a
start (with GPS on or off and the Pi's uptime), a clean stop, the phone gone or
back after 60s, the GPS fix ok, stale or lost after 60s more — so a start with no
stop before it marks a crash or a power loss. The heartbeat carries the GPS
state and the Pi's temperature and throttling, `/api/status` carries the last
beat, and the panel's connection row says "GPS: no fix for N min" or "Pi
under-voltage" only when something is wrong. A skeptic found the first build
stamped up rows after a backwards NTP step hours wrong and could repeat ids
across boots (ids are now a random per-run token and a count), and doctor's
"stamps run forwards" failing on the start row a power-cut boot writes before
NTP (up rows are now set aside there).

Merged onto 📷 Snap, two answers had to become one. Snap had moved the status
answer into `statusNow()`, which a snap's status.json shares, so the heartbeat
went there rather than back into a second copy. And the health line's new
`seen` fields were a second computation of figures `counters()` already gave
Snap's reader.json from the same counters; `counters()` is now the one source
(with the median rounded and the flags plain booleans, as the row wanted), and
the health side adds only what it alone knows, the corners' state. A snap's
reader.json now carries the GPS and Pi fields of the last beat too, so it says
all of what the panel was told.

**A brownout in the car was seen only by `last -x` typed by hand (the 7 Nov 2026 shift: a boot with no shutdown before it, the server's "Uber Scan serving" at 04:09Z right after an order taken at 23:02 EST, and no software crash message anywhere).** The firmware's own witness, vcgencmd's since-boot under-voltage bit, rode the beat to the panel and the `seen` rows, and reached the log the driver pastes back nowhere. Now: scan_pi.PiHealth.warn_new logs "WARNING: the Pi reports under-voltage now (vcgencmd get_throttled) — check the power lead and the car's socket" the FIRST time each throttle word appears, now or since boot, once per word and half (the since-boot bits never clear until a reboot, so a line a sample would be noise); `power_part` puts "power: under-voltage now" / "power: under-voltage since boot" (and any other word beside it, "throttled since boot") on the health line, only when a word is set, before the crop (Health.report's new `pi`, PiHealth's `last`; still PI_EVERY = 30 s, a file read and one vcgencmd). server.js keeps run-state.json beside the journal (git-ignored with its `.part`): at start {v, boot, startedAt, clean: false}, `boot` the kernel's boot id (/proc/sys/kernel/random/boot_id; `BOOT_ID_FILE` for the suite); on SIGTERM/SIGINT {v, boot, stoppedAt, clean: true}, written before the exit. A start that finds `clean: false` says, beside the banner, "previous boot ended without a shutdown (power?)" when the boot id differs, "the server's previous run, this boot, ended without a clean stop (killed or crashed)" when it is the same, and a cause-unknown line with no id. Not `last -x`/wtmp: the server is not root, wtmp's format is the C library's, and the marker answers the one question asked — did the Pi go down under a running server. **Panel:** already there, checked and left: with under-voltage NOW the heat guard is on at the same sample and the connection row's chip says "LOW POWER" with no temperature beside it (rpi/test_dashboard.py 'a weak supply and a stale fix', 'LOW POWER · GPS: no fix for 123 min'; rpi/test_layout.py fits it at 480x320 and 800x480). Checks: rpi/test_scan_pi.py ('[power]': vcgencmd stubbed at 0x0, 0x50005 and 0x50000 — no warning, four warnings once, none again; power_part's six shapes; the health line with and without), rpi/test_server.py ('[run state]': a first start silent and marked unclean; SIGTERM marked clean; a clean stop silent; a SIGKILL then another boot id "previous boot ended without a shutdown (power?)" beside the banner; a SIGKILL in the same boot the server's own run, never "power?"). Open: a run-state.json from before this build is absent, so the first boot after the upgrade says nothing; a SIGKILL by systemd's stop timeout at a real shutdown reads as "killed" this boot, or "power?" across the reboot — the scanner's `up` rows and `last -x` still tell the two apart.

**After its first roll, the card's backup re-sent every archive on each ten-minute tick that carried a new offer (rpi/sync.py at f1ad54d).** The rolled card's all-time check compared every row on the card now with the copy's count from the top of the run, so this shift's unsent rows read as a gap, the floor went to 0 and `rows_since` sent `.1` and the live file again. Simulated with invented rows, 50 in `.1` and 10 live, all on the copy, then one new offer: "holds 60 offers and this rig holds 61", 61 rows sent for 1, the line hidden by the unit's `--quiet`. Three neighbours had the same ending. The rig counted lines where the copy stores (id, seq) pairs once and refuses rows with no id or seq, so one pair written twice (append()'s fsync retry, a failing card) left it a row ahead for good. A gap found inside the thirty-day window, all of whose missing rows are at or after `since`, was closed from 0, the fast-clock shift's shape. And every tick parsed every journal file into dicts to count it, at full priority beside the OCR. **Now** the all-time count stops at the copy's newest row (undated rows still counted, at 0); the rig counts the pairs the copy would store (`_pair`, server.js syncKey's rule); a window-only gap sends from `since`, while the rolled and old-copy checks still send from 0; `rows_since` reads the archives whenever the floor falls before the live file's oldest dated row, so window rows held in `.1`, and a roll that lands between two ticks, still go; the gap line is on stderr. The count reads each archive once into `<journal>.tally` (keyed by size, mtime and inode, so it follows the file down the chain; one unreadable or for other contents is ignored) and streams the live file once, keeping the rows the ordinary tick sends; a non-number `at` is undated instead of a TypeError. The unit gets `Nice=10` and `IOSchedulingClass=idle`, as the update unit has. Measured over two invented 52.6MB files of 38,000 rows: 0.73 s and a 278MB peak before; 0.40 s and 37MB with the tally (0.65 s, 39MB on the run that writes it, a 1.2MB tally); the Pi not measured. Checks: rpi/test_sync.py 225 → 252 (a rolled card level with the copy plus one offer sends 5 rows, not 61; a duplicated pair and three malformed rows quiet on two ticks; a window gap in `.1` closed from `since`, the next tick quiet, `--all` still 100; a row the roll moved to `.1` before any tick; the tally's hit, roll, unparseable and foreign cases; the string `at`; the unit's priority). Each was seen to fail on f1ad54d's sync.py except the tally's own, which need the new functions. The damaged-archive check now spreads its live rows over two hours, because a live file younger than the overlap hour is one that rolled inside it and `.1` is then read on purpose. Open: a fast clock still makes each tick with a new offer send thirty days, not the archives, until real time passes the stamp.

### The panel

**A health window whose only news was "a card reached the journal" was thrown
away, and the offers page then called that card missing.** `saw` goes up on the
first read that finds a payout; `kept` goes up on the read that lands the row.
They are different moments, and `Health.report` resets the window between them
whenever a boundary falls in the gap. On the owner's own week **104 of 1,166
offers** have at least one read between the two — median 3, p90 5, max 7, which
at a 1.85s read is three to thirteen seconds.

`note_tally` refused to write any window without a `saw`, so when no other card
arrived in the second window the `kept` was dropped; the health line was gated
the same way, so the log said nothing either. `server.js` sums both over the
rows that exist, so a 1 and a 0 reached the offers page as "**1 offer is
missing from everything above**" — about a card sitting in the journal. That is
the figure whose whole job is to say what the file is missing, reporting a miss
against a file that is complete, which is the fault the forty lines of comment
around it were written to fix for glare frames, arriving through the window
boundary instead. At 1,166 offers over 27.9 driving hours it is on the order of
one phantom a week, and the point of the number is that it is trusted.

`worth_recording` is now the single rule and takes either count. The gate is
kept, because a quiet two minutes with the phone out of the mount is still not
evidence and would bury the windows that are.

**The kept engine's failure policy was the opposite of what two texts said, in
both directions.** `rpi/pipeline.py`'s own header and `rpi/README.md` both say
that any failure — a missing library, a missing symbol, an init returning
non-zero, an exception mid-read — hands the read back to the binary
permanently, with one line in the log. The handler stated a third thing in its
own comment, "this one is dead; the next read builds a fresh one. Twice in a
row and the library is the problem", and honoured none of the three.

A failure inside the constructor never reached `_tess_off` at all:
`engine = engines[key] = _Tesseract(...)` does not assign when the constructor
raises, so `engine` was still None and the `if engine is not None:` guard
skipped both the close and the giving up. An `Init2` returning non-zero — no
`eng.traineddata` where the library's NULL datapath resolves, easily different
under the systemd unit from the shell the binary was tried in — therefore
printed nothing, left the library live, and made the rig re-attempt
`TessBaseAPICreate` and the LSTM model load **on every read for the rest of the
shift** before running the binary anyway. And the retry policy the comment
described was never implemented: nothing counted to two, and one exception
inside `read()` already turned the library off for good.

Permanent is the right one and is what was promised. The existing check could
not see any of it: it set `_TESS_SAID = True` with the note "the message is not
what is tested" and never looked at `_TESS_LIB`, so the missing log line, the
still-live library and the per-read model load were all invisible to it.

**Seven screens name the reason a verdict was withheld, and every one was
missing a different one.** `rate()` can refuse to price a card for six reasons
— `pay`, `time`, `rate`, `speed`, `leg`, `screen` — and seven surfaces turn
that into words: the Pi's panel and its voice, the driving view's label and its
voice, the phone scanner, and the keypad's label and its refusal toast. The
panel had no `leg`; the voice had no `rate`, `leg` or `screen`; the driving
view and its voice had no `screen`; the phone had neither `leg` nor `screen`;
the keypad had no `rate`. Each fell through to "READ AGAIN", so the same card
was named on one screen and unexplained on the next.

The project had already fixed one instance of this drift and left five behind:
`rpi/scan_pi.py`'s own comment says the `rate` entry was added "because without it
this panel fell back to READ AGAIN while the other two screens named it".

*And the check written that day to stop it happening again could not see the
two reasons that were forgotten next.* It derived the list from
`inspect.getsource(doubt)` and took the `return` values out of it, which finds
four of the six: `leg` and `screen` are decided in `rate()`, not in `doubt()`,
and are assigned rather than returned. So the panel had no name for `leg` for
as long as `leg` existed, under a check whose own comment said the next reason
could not be forgotten and a paragraph in `rpi/README.md` repeating it. That is
the sixth fault class — a check that cannot fail for the case it names — and it
is worse than no check at all, because the sentence beside it is believed. Both
have been corrected, and the derivation moved one step back: the list is the
parser's, and the lint holds the list against the source.

The gap is sharpest on the keypad, because `rate` is the ONLY reason that
catches a decimal that slipped while staying inside `SANE_PAY`. **$11.84 typed
as $118.40 is one wrong key** — 0 instead of `.` — and over twenty minutes it
is $355/hr. The pad refused it correctly and then said "CHECK THAT AGAIN" where
`scan.html` and `live.html` both name the two figures. `index.html` includes
the shared parser for exactly that refusal; the sentence the driver read did
not agree with it.

The WORDS stay with each screen — a 480x320 hat, an 800x480 panel, a phone, a
keypad and a voice genuinely need different ones — and the LIST is now shared:
`DOUBT_REASONS` in both parser ports, with `TYPED_DOUBT_REASONS` for the four a
typed entry can reach. The keypad builds `rate()`'s argument itself, with no
legs and no card text, so `leg` and `screen` cannot fire there and naming them
would be a dead branch; `rpi/test_lint.py` refuses both directions. It also
holds the list against what `doubt()` and `rate()` can actually return, so a
seventh reason cannot be added without every screen being told. Nine mutations
die, one per table plus the list itself.

**Numbers in the documentation that nothing counted, and had drifted.** Both
of these are the fifth fault class, in the two files that describe this
project rather than run it.

  - **The caption table was miscounted in its own suite, twice.**
    `rpi/test_layout.py` said "only two entries" declare a tail the 3.5" hat
    may ellipsise; **three** do. The third is `the figure at its longest,
    nothing found`, whose tail is `" · 1 not found"` — added deliberately
    because "not found" and "not asked" are not interchangeable, and then left
    out of the record of what the clamp eats. The same file said the row "can
    say twenty things" where it can say twenty-one. The entry above this one
    repeated the first of those, naming two of the three tails.

    Corrected, and the suite now ASSERTS both numbers rather than describing
    them, so the next entry cannot be added without that paragraph being read
    again. Both assertions die when the old figures are put back.

  - **The two suite tables were stale in 24 of 36 rows and disagreed with each
    other.** Measured against a real run: `tests/corpus.test.js` was 720 in
    `rpi/README.md` and 681 in `SCANNING.md` against **793**;
    `rpi/test_layout.py` said 429 against 795; `rpi/test_server.py` said 48
    against 157; `rpi/test_lint.py` said 59. And `rpi/test_gps.py`, 89 checks,
    was in **neither document** — a whole suite with no row anywhere.

    The counts cannot be checked without running everything, which is what
    `tools/test.sh` is for. What can be checked is that no suite is missing
    from the list, which is the half that goes wrong in silence: a suite is
    added, nobody writes the row, and nothing ever says so. One check per
    suite file now, 37 of them.

*That guard caught its own author within the minute.* Adding those 37 checks
took `rpi/test_lint.py` from 156 to 197 and made the row just corrected for it
stale again — which is the whole argument for the table above in one move.
(This sentence said 193, which was the count before the ledger entry beside it
added four more backticked paths for the file-exists check to walk. The
commit's own README row says 197. Two numbers written minutes apart, in the
entry about numbers nothing counts.)


**Two notes on the driving screen that described a moment long past, one of
them masking the note that was about now.**

  - **The notice strip read "starting scanner" between every pair of offers,
    all shift.** `phase` is set from any message carrying a `phase` key and
    never cleared. `rpi/autopilot.py`'s last word before it `execv`s into the
    scanner is `{phase: 'scanning', message: 'starting scanner'}`, and
    `rpi/scan_pi.py` emits **no phase at all** — so that message was the last
    one there would ever be, and the between-offers branch appends
    `p.message` to the strip unconditionally. That branch is where this rig
    spends most of its time, as the dashboard suite's own comment says.

    A phase is a moment, not a state, so the spent one is dropped when the
    scanner itself speaks — the thing it was narrating has happened. Only
    `scanning`: `error` and `aim` are states a driver has to act on and must
    outlive a heartbeat. The headline does not move, because
    `PHASE_LABEL.scanning` is `WAITING FOR AN OFFER` and so is the fallback
    when there is no phase at all.

  - **`trackNote` printed a lifetime counter in the present tense.**
    `QuadTracker.jumps` counts every re-lock since the process started and is
    reset nowhere — not even by `start_over`, the ⟳ Re-find path, which
    clears `misses`, `_off_since`, `agreeing` and `_candidate` and leaves this
    alone. So one re-lock at any point put "re-locked on the phone" on the
    detail line for the rest of the shift. The rig's own health log carries
    the same number correctly labelled, "re-locked %dx since start".

    **The cost was the note underneath it.** The three clauses are an
    `else if` chain with the lifetime count sitting between two LIVE states,
    so after the first re-lock the drift note could never be shown again.
    Saying a true thing about the past in the present tense cost the one note
    here that is about now.

    Not replaced with a recent-re-lock note, because nothing measures one:
    `status()` publishes `jumps`, `moves`, `misses` and `rebaselines`, and
    every one of them counts since start.

*Why the suite could not see either.* Every phase check in
`rpi/test_dashboard.py` pushed `message: ''`. The probe added here sends the
message the rig actually sends, and reads the strip from the between-offers
branch. Three mutations die: the spent phase kept, the wrong phase cleared,
and the `jumps` note put back. 565 checks to 568.


**The panel's caption row had a budget written where nothing could enforce it,
and it was not a budget that could be kept.** `live.html` states the rule at
the `mapDrew` call — "this line is a row of the panel, and at 15px a sentence
that explains itself fully runs to three of them" — and then emitted sentences
that took six.

*The entry that filed this was wrong twice.* It said "nine sentences up to 125
characters". Measured by rendering each one through `rpi/test_layout.py`'s own
machinery and counting rows off per-character client rects: **twelve forms off
ten branches**, the longest fixed string 127 characters — and the worst line
has no length of its own at all. `if (badEnd)` interpolates a place read off a
card, bounded only by the parser's `MAX_PLACE` of 60, so the line runs to 171
characters and six rendered rows. That is the case a driver actually hits: it
is the sentence naming which pin is wrong, on the card where they are trying to
find out.

*Capped in rows, not rewritten, and the measurement decided which.* One row is
not reachable at 480×320 for the mode's own figure line, so the budget is
restated as rows and enforced in CSS — `-webkit-line-clamp: 2` on a dashboard
panel, `3` on the hat, both derived from the detour line's own rendered height
on each panel rather than chosen. The map's floor goes from 301px/104px to
334px/154px; 104px was below the suite's own floor for "a map rather than a
texture". Three lines declare a trailing clause the hat may eat, and
that is all any of them loses: `" · 1 not asked"` and `" · 1 not found"` off
the detour's tally, and `", so no distance"` off the misread-name line. (This
said "two lines" and named two of the three; `rpi/test_layout.py`'s own
comment said the same, and both were corrected once the table was counted.
The suite now asserts the two numbers rather than describing them.)

*And the line printed `&amp;` where the `&` should be, on 39.2% of places.*
`mapSay` assigns `textContent`, which needs no HTML escaping, and the caption
ran the place through `esc()` on the way. **520 of the owner's 1,325 distinct
places contain an `&`** — "Hawthorn Dr &amp; Shady Gin, Dorvan" on the glass.
It now goes through `shortPlace`, which cuts at a space near twenty characters
and does not escape.

*36 of the 196 new checks could not fail, and that was caught before they
landed.* The caption table filled an undeclared "what may be cut" field with
the whole sentence, making `_text.startswith(_keep)` and `_drop == ''` true of
every string. Only rows that declare the field are linted now: 819 → 783. And
the clamp itself is checked rather than only its effect, so `cap` is no longer
the same number answered in two places — the suite could have said 2 while the
stylesheet said 4 and every row-count check would still have passed.

**A journal that had stopped taking writes was invisible on the glass.** A
read-only SD card is the classic Pi failure, it is completely silent, and
everything above it goes on working: the rig reads the card, prices it, speaks
the verdict and paints a green ACCEPT while nothing reaches the one file that
cannot be regenerated. The only sign was a line in a log on a headless box.
The driver's own tick already reported its failures, because that write goes
through a request that can answer 500 — the offers themselves are written from
inside the scan loop with nobody to answer, so the notice now rides the
heartbeat beside `tooBright` and `refindRefused`, and leads the note list in
both branches of the panel.

Worth knowing if this is ever touched again: with the notice and the wire both
in place and the loop not passing it, every suite still passed and the panel
was still silent. The check that closes that gap is in `rpi/test_loop.py`,
against the real `main()`, and it is the only place that link can be reached.
The panel's two branches also build their notices separately, and `render()`
picks between them on `last.ready` — a phase message alone does not move it,
so a check that means to measure the between-offers branch has to send a
reading that is not ready.

**Two copies of the 4am day boundary, and nothing held them together.**
`advice.js` holds the number — the area ranking needed to know how many
separate OUTINGS a town was seen on, which is not the same question as how many
calendar dates — and `journal.html` and `map.html` read it from there. The
driving screen does not, because it does not load `advice.js` at all: it is the
screen in the car, it has to come up from the service worker with no network,
and pulling a library in for one integer would be paying for that at the worst
possible moment. So the second copy stays, and it is on purpose.

What the copy costs is drift, and the drift would have been silent and
expensive. The boundary decides which offers belong to tonight, so a panel at 4
and a journal at 3 print two different takings for the same shift with neither
able to say which was the shift — the same fault the `MAX_PLACES` and
`TEXT_KEPT` checks in `rpi/test_lint.py` exist for, arriving through a copy
this project decided to keep. So the copy is allowed and the drift is not: the
same file now reads the integer out of both sources and compares them, and
asserts that the two pages which *can* import it still do rather than quietly
growing a third. All four failure shapes were mutated and each killed a named
check.

**The pair line outlived the order it was about, by one second, for ever.**
`render()` runs on the one-second tick and repainted `showStack(r.stack)` from
`last` — the stored reading, whose stack was computed while an order was still
held. That undid all three of the page's own `showStack(null)` calls: press
Drop and "+ $26 to $35/hr with the one you have" was back under the verdict a
second later, beside a Drop button that had already gone, until the next
reading arrived 2.5 to 6.0 seconds after. The un-tick path never even
flickered, because that handler calls `showDrop` and `showDest` and not
`showStack`.

`server.js` fixed exactly this on the RELOAD path and its comment describes the
same screen — "press Drop and reload, and the panel showed '+ $25-50/hr with
the one you have' under the verdict while the Drop button beside it was hidden
because nothing was held" — and wrapped `/api/status`'s `last` in `withStack`.
The live path was left holding the reading's own copy. The page now applies
`withStack`'s own rule to the stored reading: no hold, no pair line.

It bites in the ordinary stacking case, which is not rare on this driver's
week: 58% of accepted jobs have a `go`-rated offer arrive while they are still
running, and 7 of 30 consecutive ticked pairs actually overlap. The check waits
a full tick after the press, because the press itself clears the line — the
fault is what the repaint puts back — and it is measured on both panels.

**The one page that must survive a dead network never asked for the offline
shell.** `sw.js` lists `live.html` in ASSETS and this project states the
panel's offline requirement as a hard constraint — it is the screen bolted to
the car, and it is the stated reason the panel does not load `advice.js` for a
single integer. It never registered the service worker. The only three
registrations were `scan.js`, `ui.js` and `journal.html`, so the panel was
covered only when the same browser profile had already opened the keypad, the
phone scanner or the offers page, and then only because `sw.js` claims clients
at scope `/`. On the Pi that is usually true — `index.html` is where the driver
lands and `ui.js` registers there — so the exposed profile is a browser pointed
straight at the panel's own URL and nothing else, which is the dashboard
and the 480x320 hat.

*The obvious fix is dead code on this page, and the check is what proved it.*
Copied from the keypad, `window.addEventListener('load', ...)` registers
nothing at all: the panel holds an open MJPEG stream, so the load event never
fires. Written that way first, the new check timed out waiting for `load` and
counted zero registrations — so the version that looks right in a diff and does
nothing was caught before it shipped. It registers at the end of boot instead.

The existing checks made the gap look covered without testing it:
`rpi/test_scanjs.py` asserts every `.html` in the directory is in ASSETS, which
is a check about the LIST, and separately that `scan.html` registers. Nothing
asked this page. It does now, in a browser context that opens nothing else,
because sharing a context would test the mask rather than the gap.

**The fourth figure in the raw row was the net one.** The submetrics under the
headline are the readout a driver checks against the phone in the two seconds
before a card times out, and three of them matched it. The fourth was `perMile`
off the reading, which is (pay − miles × costPerMile) ÷ miles — so $14.00 over
7.0 mi printed $1.70 sitting between the two boxes that divide to $2.00, and
nothing on the glass closed the gap unless the driver already knew what the rig
charges a mile. It is now pay ÷ miles. Nothing is withheld by that: the working
line directly below spells the deduction out in full, and the offers page and
the keypad both still carry the net rate, the keypad in a row that says "net
per mile" and means it.

*A cross-check, not a decision rule.* Settled's measurement stands — ranking
offers on $/mile earns $16.03/hr against $19.80 for $/hr — and this changes
nothing about what picks the offer. What it covers is the case the driver named:
an app that is twenty minutes optimistic raises no doubt at all, because
`SANE_MINUTES` runs from 2 to 240 minutes, so on exactly those cards the
headline is quietly wrong and pay over distance is quietly right. That case had
no reading anywhere on the panel.

*It survives one of the six doubts and no others,* because `doubt` names which
figure the reader cannot believe: `pay` would make this the same impossible
payout divided, `rate` and `speed` each leave either half open, `leg` means the
distance is a fraction of the journey, `screen` means there is no card at all —
and `time` is the one where the pay and the distance have each passed their own
test, which is precisely the card this figure exists for. Refused outright when
the distance is doubted, and when there is no distance, which is every delivery
card that states a deadline and no route.

*The denominator guard was deleted because no input could make it matter.*
Written first as `r.miles > 0 &&`, mirroring offer_parser's own
`miles and not miles_uncertain`, it looked like the load-bearing half. A
delivery card sends `miles` as null, the division comes out Infinity, and
`money` already answers `--` to that, to a zero and to a NaN — so the mutation
weakening it to `!== 0` survived the whole suite. The missing-distance case is
`money`'s refusal, and the check now kills a mutation there instead. Six
mutations, six named killers, one of them in a function three hundred lines
away from the change.

*And the README had been describing the raw formula all along.* Its math block
said `$/mile = pay / miles` while every screen in the project divided `net`,
so the one document that states the arithmetic had never matched any of it. It
now says `net / miles`, and names the driving panel as the one deliberate
exception.

**The shift row's median was the typical OFFER, printed one separator after the
driver's own takings.** `shiftSummary` builds it from `counted.map(o =>
o.perHour)` — every offer the window read — and 935 of the week's 1,166 were a
PASS. The words in front of it are "took 10 for $140 net", so the figure read as
the rate of the jobs just named. Replayed day by day on the 4am boundary against
the median of what was actually ticked:

| day | the row said | the jobs taken ran | out by |
|---|---|---|---|
| 13 Sep | $14/hr | $25.50 | 1.88x |
| 15 Sep | $11/hr | $21.70 | 1.96x |
| 18 Sep | $15/hr | $34.40 | 2.28x |
| 19 Sep | $17/hr | $31.00 | 1.82x |
| 20 Sep | $17/hr | $25.70 | 1.51x |

Pessimistic on all five driving days, beside a $25 target it looks measured
against. The offers page had this exact fault and its cure was to name the
population; its big figure reads `typical offer`.

*Copying those words was tried, measured, and is wrong on this screen.* The row
is ellipsised from the tail, and at 480px "typical offer -$17/hr" put the digits
at 507px against a box ending at 468px — the label ate the number it was
labelling, which trades the first fault class for the second. "typical" alone
overshot by 5px. The budget is exactly the seven characters `median ` already
spent, so the figure goes FIRST and the noun joins the tail: `-$17/hr an offer`.
That is the one arrangement where naming the population cannot cost the figure,
and it follows the rule this row already states — the figures lead, the count
and the set-aside are what a small screen loses.

*The check that proves it had to be rebuilt once.* Ranging over the digits at
480px was right; anchoring the range to the words beside them was not. A
mutation that changed the label made the measurement SKIP rather than fail,
because the regex stopped matching and the assertion sat behind a guard. It
finds the line's one rate by shape now, so the wording cannot switch it off.
Four mutations, four named killers.

**The pair row painted "take both" green under a PASS, and the record went on calling that green what the panel said after it was gone.** The pair line's green meant the time-weighted blend of the held job and the offer cleared the target, so money already earned carried the colour. Replaying week.csv with the 31 marks and holding()'s ×1.5 + 10 min expiry (target 25, 30c/mi) gave 267 pair lines and 71 greens. 45 of those greens were offers whose own net rate was under $25: 30 under PASS and 15 under CLOSE CALL. Redefining green as "own rate clears the target" would repeat the headline: it disagrees with the headline 0 times in 267. So the colour was deleted (ba1298b). The trap was the record: s.state stays on kind:'pair' rows so their shape holds, but the offers page read it as "Called it: take it", in the tally and in each row's dot. Rows since then carry stackShown:false and said, the headline's verdict off the card's own offer line. journal.html reads both through one pairSaid(). Older rows, which have no stackShown, still read stack.state, because on them it was on the glass. Checks: test_dashboard "...and the pair row takes no verdict state as a class"; test_server "...recording the verdict the panel showed for that card" and "...and that the pair line's own verdict was not on the panel"; test_offerspage 'pair era' feed (8 checks) and "...and no verdict colour on it either".

**⌖ Dropoff asked to be pressed on 400 cards a week that the panel was saying to PASS.** The ask was measured with DROPOFF_NOT_STATED over week.csv rows that have no dropoff: 457 cards, split no 400 / go 29 / warn 28, and all 4 ticks in that set were go or warn. The ask is now gated on the card's own verdict, which the offer line carries, and never on last.state. showDest runs before `last` is updated, so last.state can belong to the previous card. The ask drops to 57 a week. The offer line is re-told when that verdict moves on the same card, for example an item count read late that moves billed minutes but not the card's own. Otherwise the offer and the headline disagree about one card. Frame by frame over the week's stored scans, this happens on 1 row of 1,166. Checks: test_dashboard "...but does not ask to be pressed on a card the panel says to pass"; test_scan_pi "the offer carries the verdict its own card got"; test_loop "...and told again, same id and same journey, when its verdict moved".

**There was no way to keep a picture of the driving screen short of a phone
held up to the glass.** The panel is a browser on the Pi's 800x480 display,
driven by a bluetooth mouse, with no Print Screen key in reach, and the bar
already holds six (Settled). 📷 now sits at the end of the status row beside
the connection dot, costing the row and the bar no height; its width comes out
of the shift line, so only the camera is drawn (the word went to screen
readers: with it the median's digits are cut by 16px at 800x480, without it
they keep 22px). It is not drawn on the 480x320 hat or a phone, where even the
camera cuts the median (19px, 34px); `snaps.html` carries the press there.

`POST /api/snap` keeps `panel.png` (grim, then scrot or import, run as an
argument list and killed after 8s, with the desktop found the way a systemd
service must: `/run/user/<uid>`, the `wayland-*` socket, then `:0`), the camera
picture with its age (called old past 12s), what `/api/status` says, and
`snap.json` naming every missing part and why — word for word on the control.
The NucBox keeps the status and says why it kept nothing else. The newest 40
are kept; the reply and the log name what was removed. `snaps.html` lists them
newest first with thumbnails and download links; files are served only from
folders named the way a press names one, then checked by realpath.

The traps: a Pi whose clock still says 1970 names its new snap as the oldest,
so pruning would have deleted the press it just made (never the folder just
made now, and the note says so); an empty folder for a press that kept nothing
was removed after the reply, so a list straight after still showed it; serving
by path alone would serve any real folder inside snaps/; an X tool on a Wayland
desktop photographs only the X windows (Wayland is tried first); and a layout
check on a 101-character answer passed with the cutting removed (now the
202-character worst case). About fifty mutations across server.js, live.html,
snaps.html, journal.html, .gitignore and sw.js, each caught by name. The
snap-size figures (82kB panel PNG) were measured on Chromium's encoder and
should be re-measured on the Pi with grim.

**An independent check of the merged 📷 Snap found three faults it shipped
with.** A snap's age subtracted a stamp written before NTP from a now read
after it: measured, "20732 days ago" one way and 0 the other (now null, "age
unknown", whenever either side is below CLOCK_BELIEVABLE_AFTER). Two presses at
once on an unset clock with a full shelf deleted each other, because pruning
spared only the pressing folder (now every folder still being filled is
spared). And a failed write left a torn camera.jpg, status.json or snap.json
that the list then counted as kept (now unlinked before the reply; an
unreadable snap.json is told apart from a missing one). Also fixed: the PNG
check wanted only the signature (now IHDR and IEND too); serving and listing
disagreed about a link inside snaps/ (serving now asks the list); pruning was
said only in the JSON (now on the control); and where 📷 is drawn had three
different rules (now one, the status row's own width, measured on eleven
panel sizes). Nine unchecked branches each gained a named check. On the rig,
the first real snap measured panel.png at 212kB (scrot, X11), not the 82kB
Chromium's encoder gave, so forty snaps are about 9MB.

**📷 Snap now also asks the scanner what it last read.** A sixth handoff
request, `.snap.json`, taken with the same age guard as a ⌖ press, is
answered once with reader.jpg (the card the reader was handed, before
preprocess) and reader.json (that read's text, parsed fields and rate, the
health counters, the heartbeat flags, and GPS state). The server waits at
most 4s, polling, and says which part is missing and why. When the reader and
the panel both name a card and they differ, the line says so first — the
first version also fired when one side simply had no card, after a restart,
and a skeptic caught it. Each press appends one collection-only
`kind:'snap'` row, stamped when it is written (stamped at the press, it could
land up to 8s behind offer rows and read as a clock step to doctor.py), which
every journal reader passes over. On the NucBox the camera and the reader are
recorded together as not applying. Still open: the 3s answer window against
the 4s wait is measured only on the development box (3.0ms median, 5.1ms
worst), and the answer time on the Pi needs measuring.

**The panel said "no offer on screen" over a card whose pay the box had cut
off.** At 15:45 on 8 Oct the top edge of the card box ran through the middle of
an Uber Est. delivery card's $14.48. The reader got the tip line, the deadline,
8.6 mi and both addresses; the reading went out with no verdict, and the line
under the verdict said "scanner running, no offer on screen", a claim about the
phone the page has no way to know. `noVerdictSaid` now says what the reading
got, in words and no figures: "pay at the box edge — not trusted" when the
reader dropped the read for a payout flush against the box's top edge, "pay, no
time — box may cut it off" for a payout with no verdict, "no pay read — box may
cut it off" for a time, deadline, distance or place with no payout, and the old
sentence only for a reading that got nothing.

*The one card the rig KNOWS the box cut was the one the first version still
called "no offer".* `money_is_clipped` answers a payout flush against the box's
top edge with `parse('')`, and emit() sent that as an empty reading with nothing
saying why, while the scanner's own log said "the payout sat against the top
edge of the crop" — the tight box of `rpi/README.md` lost the payout that way on
13 of 42 cards. The 8 Oct card missed that path only because its cut digits read
as "gg Pit.". emit() now sends `clipped` and the loop passes it
(`rpi/test_scan_pi.py` 3 checks, `rpi/test_loop.py` 2 through `main()`, three
mutations).

*Not "a card is in view", which is the obvious sentence and false the other
way.* Of the corpus's 19 texts that read no payout, 18 read something and 12 of
those are not cards: the zone prompt (5) and Uber's map screen (7), every one of
which reads as 39 minutes and 1.0 mi. The map is the navigation screen a whole
delivery sits under, so "no pay read — box may cut it off" will be up for long
stretches of every delivery; it claims no card and its hedge is what keeps it
true there (a fixture off that corpus text holds it). On the real week's 5,491
stored frames — offer frames, which the navigation screens are not — the no-pay
line would have shown over the zone prompt and nothing else, 19 frames on five
prompts.

*Each sentence is no wider than the one it replaced, because `trackNote`
appends to this line.* The first wordings fitted alone and wrapped beside " ·
tracking 30px" at 800x480 and on the 3.5" hat, lifting the verdict label 12px
and 5px where the old sentence with the same note (226 of 228px on the hat) had
stayed on one line; the suite had measured `track: None` only. Shipped: 143.8,
144.7 and 150.7px against the old 157.7 at 10px, 230.0, 231.5 and 241.0 against
252.3 at 16px. `rpi/test_layout.py` measures every sentence alone and beside both
notes against the old line with the same note, on three panels in both pictures;
a "page still fits" check that could not fail (#app clips) was deleted, and
"every letter on the glass" is the one that sees a line run off. 46 checks in
`rpi/test_dashboard.py` hold what it says, off the rig's own 8 Oct reading
verbatim and one fixture per field the line is said off, each fixture held to
the fields emit() writes. Mutations: one per field, the clipped branch, the old
sentence, a figure on the line, "card in view", a line that needs a place, the
flag left off the wire or the call, and five wordings or wraps for the layout
(the lane's own first sentences among them) — each killed by name.

**The offer count lagged a saved card by up to three minutes, and the comment
beside the mark said marking was the only thing that changes it.** At 15:05 on 8
Oct the rig's own panel read "✓ 0 · 0 offers" under a card whose row had landed
27.6s earlier (offerAgeMs 27566). The page now asks five seconds after the
scanner's `{offer: …}` line (`emit_offer`, sent once the row is appended and the
file closed), once however many lines arrive in those five seconds (2.8 rows an
offer on the replayed week, up to ten for one card). A mark inside the window
answers the pending ask, and a hidden tab is left owing and asks on its first
visible tick. Replayed one line a card against the week's landing times: 1,099
asks rather than 1,166, at most nine in any minute — a floor, since a card's
later rows send lines the export has no times for; counted over the 3,265 rows
of the replay that measured `WEEK_BYTES`, each frame a read time after the last,
1,416 asks rather than 3,265, at most ten in a minute. *That is outside the
"every few minutes" budget of `/api/journal/newest`, on purpose and on
measurement:* only the first read of the journal pays the whole parse (44-59ms
on one week, 161-198ms on four); after an append readJournal reads only the new
bytes and /api/today measured 2.9-3.1ms median, 6.4ms worst on one week,
4.2-4.5ms and 9.9ms on four. The timer's comment and the README had justified
three minutes by the full parse as if every ask paid it, beside a second,
smaller cost for the same request; both now give the one. Twelve checks on the
page's own clock (Playwright `page.clock`), five mutations, each killed by name.

**A harmless library warning was the scanner's error.** The 8 Oct 15:45 snap has
`running: true` beside an `error` of leptonica's "Error in boxClipToRectangle:
box outside rectangle …". server.js stored every stderr chunk as `error`, and the
panel prints `error` as the reason a scanner is not running. `stderr` is now its
own field on /api/status, cleared when the next process starts. `error` is set
only by could-not-start, no-pipes, the watchdog, and the 'close' handler, which
writes "exited (<code|signal>)" plus the stderr printed with nothing on stdout
after it: a traceback, not a warning the loop read on past (a warning within
four seconds of a death that printed nothing is the one case it cannot
separate). *The obvious fix, promoting the stderr tail at exit, still hangs the
stale warning on the crash*: mutation S2, read back as "exited (3): Error in
boxClipToRectangle: …". Eight checks in `rpi/test_server.py` on one stand-in run
four times under the real server; five mutations, each killed by name.

**Leptonica's "box outside rectangle" came back on the 7 Nov 2026 rig log, over and over, beside "Error in pixScanForForeground: invalid box".** A box past the image is what the words suggest, so every crop handed to the reader was traced: the drawn box and the centred crop (Geometry.crop_box), the raised boxes (RAISE_STEPS), the remembered rescue crop (card_box), the finder's found card, the flattened second read, the map band (MAP_LABEL_BAND) and read_map_label's pill boxes. Every one already went through crop() or a max/min in pixels, and the reader is handed whole images (no SetRectangle), so none could be outside. `PL.clamp_box` now makes the clamp one named rule — a box already inside is the same floats, so the same pixels; an edge past the image moved to it, one axis at a time; an edge that is not a number the image's own (int(nan) used to raise mid-read) — applied in crop() and where the raised boxes, the remembered crop and the finder's box are made, so what reader.json says was read is the box read; map_band clamps its two fractions and map_label_image its box to the band. **What makes the two lines, measured on rendered cards (testcards) through the in-process engine, fd 2 captured:** 0 of 400 reads of random crops of the rendered screens (psm 6, 4 and 7 in turn); over screens warped through quads pushed up to a quarter past the frame, 0 of 450 reads under psm 6 and 18 of 450 under RECOVER_CONFIG (psm 4, the second look); and under psm 4, 21 of 200 reads of screens warped through quads distorted inside the frame, 20 of 200 through quads shifted partly out of the frame, 0 of 200 through mildly distorted ones. Trimming the out-of-frame band from the box changed nothing (17 and 17 of 200, every parse the same), so it is not a box past the image: it is tesseract's own page layout under psm 4 (libtesseract imports pixClipBoxToForeground, which reports both lines; that its image finder is the caller is read off tesseract's source, not traced here) clipping a box it computed itself over content cut at the crop's edge, and the read returns its text regardless. A 16 px white border round the image took the lines to 0 of 200 but changed 10 of 200 parses (some better, one payout lost), so it is NOT done: it would have to be weighed on the corpus and the money suite, and it is noise in a log, not a wrong figure. Checks: rpi/test_pipeline.py (clamp_box inside, past each edge, NaN, wholly outside; a read box past each edge of a rendered card reads the same pixels and text as the box clamped by hand, $16.05 off all four, nothing from leptonica on stderr; the remembered crop stored clamped; a map label box past each edge of the band cut as the clamped one). Open: the psm 4 lines themselves, above.

**A snap was six files, so a series of four was twenty-four, all named alike in a
Downloads folder.** The driver shares snaps with their assistant and means to
take a series per offer: waiting, the card, after the accept, the Trip Planner.
`snaps.html` now saves a snap as one `.html` (⤓ one file). It can also save a
snap with every newer one (⤓ with the N newer, the series it starts) or the
ticked ones (⤓ N chosen), as one file, oldest first. This is `GET
/api/snaps/bundle?snap=…`, built when asked and never stored. Pictures are data:
URIs, byte for byte. Each record is escaped text in a <pre>, and again byte for
byte behind a download link. The file has no script and no address outside it:
opened off the disk at 390x844 with the network off, it asks for nothing and
draws all three pictures. Each snap can carry a note of up to 80 characters,
typed on snaps.html so 📷 stays one click. It is kept in snap.json through a
temporary and a rename, and shown on the list and in the file. SNAPS_KEEP went
from 40 to 100: the rig's three real snaps are 276kB, 323kB and 246kB, so a
hundred is about 28MB. Measured over loopback on the development box: one snap
is 377,751 bytes in 8ms, six are 2.3MB in 25ms, and a hundred are 38MB in 375ms.
Over ten of those hundreds, /api/status answered within 24ms at worst, the same
as before the fix. The traps:
- A <script type="application/json"> block ends at the first `</script`, which
  tesseract's text can hold, so records travel as data: URIs.
- <pre> drops a leading newline.
- `<!--` in a record would swallow the rest of the file.
- Leaving out a name the rig did not have would hand over three snaps as the
  four chosen, so the whole request is refused.
- The stream ignored res.write's "full", so a slow phone had the series read
  into the Pi's memory behind the first snap. It now waits for drain.
- An 80-character note with no space pushed snaps.html and the bundle sideways
  on all six panels.

The lane's verifier found two more, each one question answered in two places:
- A snap still being taken was refused a note but bundled anyway. A screenshot
  half written (90,088 of 180,177 bytes) went out as "the rig's screen", under
  "no snap.json in this folder". stillKeeping() is now asked by pruning, the
  list, the note and the bundle; the bundle refuses with 409 and the list says
  "still being kept".
- A snap.json that is a link was refused by the note but read by the list and
  the bundle, which carried a file from outside snaps/ into a download.
  snapRecord now asks snapFiles, so all three say the folder has none.

The verifier also found three false comments and a check that crashed its suite
instead of failing by name; all are fixed. Forty-five mutations across server.js
and snaps.html, each caught by name. Still open: the build times are from the
development box, and the Pi's need measuring.


**The panel's small print was read at a glance from the seat, and most of it was not read at all.** Notices are chips — a state in capitals and what it means after the dot (`CEILING · miles unreadable`, `NO RATE · 7.8 mi untimed`, `SAME PICTURE · reseat its cable if this stays`), each sentence on its tooltip and one tap away, back on a second tap, a new card or 20 s; every refusal keeps its reason. On 1024x600 and larger the address and stops go 15→18px, labels 16→19 over figures 20→24, the line under the card and the status row 15/16→18/19; the notice stays at 16 (at 19 the chips took more of the card than the sentences). The status row is `● ✓7 $86 · $13/hr an offer 📷 …`; "an offer" stays, and "…" opens the rest for 10 s. Leaflet's zoom buttons are 48px on every panel. After civil dusk at the fix (MV.civilTwilight, within a minute of published Solvane times) the page dims, falling back to the last kept fix, then day, and day on a 1970 clock; test_layout holds the night palette to the day's floors. 45 mutations, each killed by name. Open: the night palette is live.html only.


**The "…" sheet and the carry-two Undo overlapped, and the map caption's refusals were sentences.** With both up the sheet's centre landed on the Undo at every size; the sheet now sits above the Undo's fixed 52px by that height plus 6px, measured whole and apart at 1024x600, 800x480, 480x320 and the phone. Map caption refusals are chips in the notices' style ("NO FIGURE · card names no pickup", "NO PIN · <place>, none fit the card"), the sentence on the title and one tap away, back after 20 s, a second tap or a new line; figures and progress lines are unchanged. `MV.captionChip` reads the chip off the sentence and shows an unknown sentence whole; test_layout holds all 100 caption forms to their chip (65) or none (35) on six panels. 11 mutations killed by name; one that failed nothing was removed.


**A Pi at its soft temperature limit was read every 10 s for screens nobody pressed for.** `scan_pi.HeatGuard` puts the automatic whole-screen reads, and only those, at SCREEN_AUTO_HOT = 30 s: on at 75°C or any vcgencmd word NOW, off below 70°C with none, held between (Raspberry Pi's Pi 4 figures, not measured on the rig); since-boot words never turn it on. It reads the beat's own PiHealth sample. The beat and /api/status say `heatGuard`; the `seen` row is unchanged. Not done: skipping card-rescue's second read while hot, which recovers a payout above the drawn box. The Pi's words on the status row became the guard's chip, cause first (HOT 85°C, LOW POWER, SLOWED 82°C), with "· fewer auto reads" alone on the row; the plain "Pi temp limit" line could no longer be reached and was deleted. 27 mutations, each killed by name.

**The driving bar changed height twice per offer.** The Took age rode on the end of its label, so with six controls up the bar went from 55px to 74 or 93 and back when the next card came up. The controls now have a fixed height of two label lines (55.4px at 17px on every landscape panel, the hat included); the age, "not saved" and "in car" are a second line, short ("59m ago"). Checks: 'the bar is the same height with and without the Took age, at <panel>', 'the Took age is whole inside its button'. 6 mutations, each killed by name.

**The panel showed the whole card while the car was moving.** rpi/gps.py decides on every fix: driving from 2 consecutive usable fixes at 3 m/s or more; stopped after 5 s of usable fixes under 1 m/s; the band between holds; a refused fix never starts driving mode, and while driving a refused or stale fix holds the state for up to 10 s (or the staleness rule, if shorter), after which it ends. Replayed through Phone.take() over the 12 Oct logs (7.9 h): 86 entries, 12 stops under 10 s, 3-5 one-beat flickers, 35.8% of the shift driving (from 123, 43 and 14-23 before the hold). The beat carries `speed` and `driving`. The card side keeps the verdict, pay, $/hr, the pair line's range and the in-car line, larger, with the first notice and "+N more"; everything else waits for a stop; a tap shows the whole card for 10 s; no button; the map, picture, row and bar do not move. 32 mutations, each killed by name.

**Moving with an offer up, the card hid what the offer is decided on: the owner's decision of 17 Oct 2026 reverses that half of the driving form.** From a snap at 16 m/s, an Uber offer of $9.31 for 34 min (8.7 mi) from a KFC to a corner in Harrowen, the panel showed PASS, $11.8/hr, $9.31 PAY and "CHECK MILES · decimal recovered", and nothing else. The owner: "it sometimes leaves info off the card ... it is better to have the full info presented." `showDriving` now puts `.live.moving` on the card side when gps.py says driving and render's offer branch will draw (`offerUp`: a ready reading, a rig that can see), and `.live.driving` (the entry above) only between offers. Moving with an offer, the card is the parked card at the parked sizes: minutes, miles, $/mi, both ends, the stops, the pair line, the card line, every notice (no "+N more"; a tap opens a notice's sentence), the in-car line and the reading's age. Put away: the read diagnostics (questions about the rig; the hat never shows them) and the ⤳ route link (a control that opens a tab over the panel, after a pair line that says the same in words). Below 1024x600 the working goes too (the sum from the figures to the headline). With an order held and the notices up at 800x480, the first notice ran off the card with it. On the 3.5" hat $/mi goes (the pay over the miles, both shown), the figures come back under a notice (parked hides them) three across, value over label, 34px where they were 46, and the rate is 6.5vw (31px) under a notice, still the largest type. The two ends get a line each (`#places .end`, each ellipsised, only for exactly two; parked keeps its one line), except on the hat. Not kept: the larger pay, rate, pair line and in-car line. Put over the whole card, those sizes ran 24 of the 48 offer forms past the card across the three panels and both pictures, 9 of 16 at 1024x600 (measured, not shipped). Kept: the driving form between offers, the held line larger, and the 10 s tap for the stops, which an offer no longer needs (a tap under an offer goes to what it lands on). No control. Checks: test_layout's moving forms, with the owner's long pickup under the notices alone and with the pair (`LONG_ENDS`), hold every offer form at every panel whole, nothing the parked card draws gone, smaller or larger but what is named, every notice, the dropoff whole on its own line; test_dashboard holds both forms, the change in the frame the card changes, a blind rig, three places on one line, and the peek between offers. 29 mutations: 27 killed by name; the two that survived had nothing to hold, and their code is gone (a hat rate rule for the pair that the parked pair rule outranked anyway, and a line-height); the ellipsis on each end first survived and is killed now that `LONG_ENDS` is long enough to be cut. Suites: test_dashboard 1317->1323, test_layout 3972->4190. Open, below: the hat beside the scene picture has no row for a pair, the figures and a notice at once.


**handoff.age read the clock before it stat'd the request, and the panel held driving mode for the fix's freshFor when the beats stopped.** age() now stats every copy and then reads the clock, so a press written between the two is aged on the next pass instead of dropped as "stamped 0s ahead of the clock" (measured on a 4-core development machine: 7-25 negative ages a run before, 0 in 800,000 after; no tolerance, the refusal of a request stamped ahead of the clock is unchanged). gps.py puts the hold's remaining seconds on the fix as `drivingFor`, and the page leaves driving mode when that runs out on its own clock, not after the fix's freshFor. Checks in test_handoff, test_scan_pi, test_gps and test_dashboard; 8 mutations, each killed by name.

**The panel stopped its own clock against an older map-view.js, rewrote the card on every message, and several controls said nothing.** `MV.nightFor` was called bare, so boot threw before the tick and a stopped rig read "just now" and green; it is guarded and each tick step runs alone. Writes compare first and built parts redraw only when what they say changes: per identical reading at 6x throttle, Map view 2.35 layouts and 38 ms became 0.35 and 13 ms, the phone view 1.35 and 37 ms became 0.05 and 8.3 ms; over a simulated hour at 10x, heap 2.04 → 4.70 MB and flat (was → 6.55 and rising), 1.17 layouts a message (was 1.97). The ⤳ route link and the "…" status link are kept rather than rebuilt (0 of 5 presses landed across a render before). A refused Undo leaves ✓ Took; the chooser drops "This card" when the card changes and says "not filed — press ⌖ again" on a refusal; ⌖'s "nothing held" calls orderDown(); the Set box hint keeps its instruction and, in the phone view, sits over the picture so the bar never narrows. The service worker is network-first within 3 s and re-caches the whole shell together, every write inside e.waitUntil, so one build's live.html never runs against another's map-view.js. A dead stream falls back to stills. Each with a named check and a mutation.

**The map flapped between full and half width on reads of screens with no offer.** The owner's 17 Oct afternoon, in Map view between offers: `setBetween` was passed `!busy`, and `busy` holds for READING_MS after any read starts, while the motion gate re-reads the Uber navigation screen, DoorDash's "Finding offers" and the zone prompts every few seconds — so each read dropped the map to half width under READING THE SCREEN and the no-offer result put it back. Now `(!busy || !!again)`: a read over a screen whose last reading came to nothing offer-like (`again`, `noVerdictSaid(r) === NO_OFFER_SAID`, the notion the label already used) keeps body.between. The column comes back for a reading with something of an offer (render's offer branch calls `setBetween(false)` in the same render, so a real card's verdict lands in one render), for a read after a reading with part of an offer (READING THE CARD), and for blind, aiming, a fault, a stale scanner, a notice or the Trip Planner's stops, as before. The first read with no reading yet (`r` null) still gives the column back: nothing says that screen is not a card, it is one read a shift so it cannot flap, and READING THE CARD is the cue the driver should see. Checks: rpi/test_dashboard.py 3 (a nav-screen read in progress keeps the map whole with READING THE SCREEN; a read after a part-offer reading is half width with READING THE CARD; the empty screen read to its end is whole again), beside the existing check that the offer's verdict is back in the same render. 3 mutations (`!busy`, `true`, `(!busy || !!r)`), each killed by name.

**An offer from the store of an order already in the car was not said to be (the owner's decision, 18 Oct 2026).** On 17 Oct a DoorDash card "$12.05 · 2 stops (8.4 mi) · <Store> / 113 <Street> NE, <Town>, 90660 GA" came up while an Uber order from "<Store> (113 <Street> NW)" was held, and nothing on the panel joined them. Now the card says "same store as ①" ("same store as in car" with one order) at the head of the address line, under the pair line; on the 3.5" hat, whose address line the card's way line puts away, "same store ①" on the pair line's first row, which there holds the range alone. A fact, not a rule or a score: the verdict, its state and rate, the range and the pair row's arithmetic are untouched. The rule is `Assemble.samePickup`: the DOOR when both sides have one (Uber's bracket, DoorDash's `pickupLine`, a tapped popup, the hold's own Trip Planner pickups) — the house number equal (O or l read for 0 or 1), the street equal less its quadrant, type and suite, one OCR look-alike (i/l/1, o/0, s/5) in a street of five letters or more; doors on both sides that disagree are two branches whatever the names say, and a chain's name at one door is one store. Else the NAME (sameStore) only when it is distinctive — not a listed national chain, a branch label ("Store 3317", "- 0020-Tellmoor") or under four letters — AND the two are proven within SAME_STORE_NEAR_MI, 0.5 mi, chosen and not measured: a pin this server keeps for the held order's own planner pickup against the card's gate-passed fix, plus the drive to the pickup the card printed and the fix's error, an upper bound; nothing to bound it, nothing said. Never "not the same". Computed in server.js (`sameStoreOf`), because the hold's tapped door, its planner pickups and their pins live only there and the pair row is written there: pair rows gain `sameStore: <holdId>`, ids only, absent when none; the reading's stack carries `sameStore` and `sameStoreN` only while the offer on record is that reading's card (the pay to the cent and the miles, the panel's `onRecordIs` rule), so it goes when the pair line goes. The hold now keeps its card's `pickupLine`. Not on the pair line elsewhere, measured: "same store as in car" (154 px) wrapped that row at 800x480 beside the phone and 1024x600 beside the scene picture, which a range, the ENDS chip and the route link leave 75 px, and put PASS outside the card. Checks: tests/assemble.test.js "same store: ..." and the 17 after it; test_server "same store: ..." (5); test_dashboard "same store: ..." (5); test_layout `...and "same store as in car" whole, on ...`, `...and "same store as ②" whole at ...` and `...the same-store note drawn moving as parked` (36). 15 mutations of the rule, 4 of the server and 7 of the panel, each killed by name. Open: the name rule needs the NucBox's pin of the held store and a card that prints its drive to the pickup, so a DoorDash card of one leg with no stops line says nothing by name; how often the note fires on a real shift is unmeasured.

**The camera and phone feed sat on the far side of the panel (the owner's request of 21 Oct 2026).** "Could you swap the camera/phone feed to the left side of the screen? I use the touch screen as a magnifying glass to read my phone while it is in the mount." The rig's 1024x600 panel is on the driver's right, so its left is the near side, and the picture pane (phone, scene and Map view) was to the right of the verdict card. Now it is on the left in every landscape layout — 1024x600, 800x480, 1280x800, 1024x768 and the 3.5" hat's 480x320 — and the card on the right. A mirror of the columns only: the columns are named in live.html's landscape block (`[pic-start] … [pic-end card-start] … [card-end]`) and every item is placed in `pic` or `card` instead of in column 1 or 2 (the card, the chooser, the Undo and the "…" sheet in `card`; the picture in `pic`; in the phone view the connection line and the bar in `card` beside a picture that takes every row), so the swap is the order of the names in the two templates. The one-column templates (no camera frame; Map view between offers) name their column both, so nothing card-side lands in an implicit second column; the between-offers rule that put the map in column 1 went with it, the template now doing it. Unchanged: the bar, its order and sizes and what is inside each pane; Map view across the whole width between offers; the portrait and phone layouts; the box-drawing taps, which are measured against the picture's own box. Found on the way: while ▣ Set box is drawing, its line and buttons are items in the pane's flex row beside the scene picture, the row is wider than the pane, and centred it spilled out of both ends; on the right that ran over the card, on the left it ran off the glass (the picture's left edge at -29px at 800x480), so test_dashboard's card box dragged from 10% in started off the screen and the driver hung in "snap: two boxes". `#viewWrap` is now `justify-content: safe center`: nothing moves while the row fits, and an overflowing row starts at the pane's edge and spills toward the card. Settled stands: no seventh bar control. Checks: test_layout 4312→4330 (the phone, the scene and the map beside a card left of the card on every landscape panel, under it upright at 390x844); test_liveview's placement check (each placed id a child of #app) holds for the named lines; test_dashboard 1357, unchanged, "snap: two boxes" the check that caught the overflow. Fast lane: not mutation-tested, the full suite not run (lint, test_layout, test_liveview, test_dashboard were).

**A Drop pressed a moment early could not be taken back (the owner, 22 Oct 2026: "fewer hands, less friction").** Drop put the order off the list, forgot its searches, pins' arming and planner, and wrote its drop row; the only way back was a fresh ✓ Took on a card long gone from the phone, which dates the order from the wrong card and loses everything learnt about it. Now, for `UNDO_DROP_MS` (10 s) after the panel's Drop — or the offers page's In car Drop, the same POST /api/delivered, bare or by holdIds (the chooser's answer included) — puts something down, the reply carries `undo: {id, forMs}` and that same button reads "↶ Undo" (live.html showDrop; on the offers page the dropped order's In car line stays, its Drop "↶ Undo"); no new control, so Settled stands: no seventh bar control. A press (POST /api/drop-undo `{id}`) restores EXACTLY what the press took, from a snapshot server.js took at the press (undoBefore: `scanner.held` cloned through JSON, the shape holding.json and a restart already keep, and Assemble's pool of addresses waiting between orders): the whole list as it stood, each order with its fields, endPin and pickupPins, planner, batch drops, add-on `of`/`ofEnds`, acceptedAt and tookAt (so its clock), in its place, through setHeld (holding.json, the scanner's handoff, the GPS drop re-armed); its kept pin outcome is forgotten so its next drop works it out afresh. **Written first:** one `{v, kind: 'undo', at, id, seq, undoes: 'drop', dropAt, holdId}` row per drop row the press wrote — ids and times only — and only once it is on disk are the orders put back (a row that could not be written puts nothing back, 503, the Undo still open, "↶ Undo · failed"). tools/shift_report.py reads the drop row an undo row names (id and `dropAt`) as never written, so the order ends at its next drop row; the fold and journal.py skip the kind as every other kind row. **Refused, nothing changed (409):** an id it did not give or already used ('nothing to undo'), after its seconds ('too late'), or once the car has changed some other way since — a Took, the GPS drop, another Drop, the offers page's untick, an expiry — ('the car changed'), rather than merging a snapshot into a car that is no longer there; a refused Undo leaves the drop standing and the button goes back to what the car says. Not offered for the GPS drop, an expiry, a Took that replaced the order or the offers page's untick: none is the driver's Drop. Every panel is told on the stream, `{holding, heldBy: 'undo'}` (with `orders` while two are carried). Checks: test_server 1052→1077 ('[drop undo]': a trip of two, the original pinned, planned and batched, dropped by holdId and put back with every fixture field equal and, on a second Drop and Undo, the server's own written list equal; the GPS drop armed again; one undo row naming the drop's own time, ids and times only; the same Undo twice and an unknown id refused; an earlier Undo refused after a later Drop and the later one restoring its own order; after 10.3 s 'too late' with nothing back; no Undo for a Drop on an empty car; 'the car changed' after the offers page's untick); test_dashboard 1368→1385 ('[drop undo]': Drop then "↶ Undo", no more bar controls than with the order in the car, a press posting the given id and the button Drop again, a refusal leaving nothing held, the Undo gone when its seconds run out); tools/test_shift_report 141→159 ('[undo]' 4: the next drop row is the end, none left is no end, another time or another kind takes nothing back); test_offerspage 551→553 (end to end against a server restored over a holding.json: the In car Drop leaves the line with "↶ Undo" and nothing held, a press puts the order back and the line is Drop again; the drop rows twice, the first named by its undo row). Found on the way: a second `function shiftSummary` (the /api/shift runner's first name) silently replaced /api/today's, and test_server's '/api/today' read timed out on it; renamed shiftReported. Fast lane: not mutation-tested, the full suite not run (lint, test_server, test_dashboard, test_shift_report, test_offerspage, test_layout and test_scanjs were). Open: the snapshot is process memory, so a restart inside the ten seconds forgets the Undo; the panel's own planner stops for Map view (heldPlan) and the read destination come back only with the next planner or ⌖, as after a reload; the race of a Took landing during the undo row's append is said and refused, its row already written.

**▣ Set box could not be confirmed: the drawing's words and buttons were under the offer card (the owner, 7 Nov 2026: "when I try to set the area to read on my phone I cant confirm the box as the text gets stuck behind the offer panel. Prioritize this first for experimental as I can't get readings to be reliable without it").** The owner's snap of 7 Nov 16:36 (build 8be872e, 1024x600) shows it: Set box lit, the scene picture in the left pane, and between it and the verdict card a column of "d / ag / cha / it / go / to / c / b", the instruction a few letters wide, the buttons under the card. The cause is the one the 21 Oct swap found and only half fixed: `#drawHint` and `#drawTools` are children of `#viewWrap`, a flex row built to centre the picture, so the drawing put a line of prose and a bar of buttons into the width the picture already filled. `safe center` kept the picture's left edge on the glass by spilling the row toward the card, and the spilt end was the part that confirms the box. Measured on the unchanged page over an offer: at 1024x600 the instruction 47px wide and 125 tall, Next 57px and ✕ Cancel 70, and the point at the centre of each the card; the same at 800x480 and on a phone on its side (844x390). Pressing Next made it worse: focus scrolls an `overflow: hidden` box to the focused button, so the pane slid 165px (183 at 800x480, 147 at 844x390), the picture's left edge went to -157px, and "✓ Read both boxes" could not be pressed at all. Upright on a phone (390x844, 360x780) it all fitted below the picture, but Next and Cancel were 42px tall. Fix, in live.html: while drawing, `#viewWrap.drawing` is a grid with a named place for each part. Upright it is a column: the instruction above the picture, the caption, the buttons. On a landscape screen the pane spans both columns, splitting them as the page does, so the picture keeps its column and the instruction and buttons sit where the card was. The card is `visibility: hidden` for the drawing's length and back, unchanged, when it ends. A column under the picture was tried first and measured worse: it took the picture from 388x292 to 361x272 and then 315x237 at 800x480, and to 241x182 then 221x166 at 844x390, shrinking between the two boxes. Three more things came out of measuring. (1) The picture is sized by its own shape while drawing (`width`/`height` auto inside `max-width`/`max-height`). The pane's `width: 100%` with `object-fit: contain` letterboxes it whenever the height binds, and at() and placeBox measure the box: kept for the sheet, that was a 410x281 box round a 375x281 picture at 844x390, every fraction sent off by up to 4%. The cost is no upscaling past the 480x360 frame, so 482x362 at 1024x600 against 500x376 at rest. (2) The instruction keeps three lines of room and the buttons two lines of label, so nothing moves between the steps. Left to their words, the picture went 41px down at Next upright, and on the landscape sheet every button 19px down under the press that had just landed on Next. A ResizeObserver also re-places the dashed and green boxes whenever the picture, the instruction, the buttons or the pane change size. Next placed the dashed box before changing the words, so upright it was drawn 41px off the picture's screen box (-0.046 of its height where 0.1 was dragged). (3) The six-second "boxes sent" line was the same fault in the scene: a 45x262 column beside the picture, its centre not on the line at 1024x600 and 800x480, the picture squeezed from 410 to 373 at 844x390. It now sits over the pane's top, as it already did in the phone view. The 3.5" hat's sheet is at 14px so the second step fits its 211px. Checks: test_dashboard "the drawing on every screen" drives both boxes at 1024x600, 800x480, 390x844, 360x780 and 844x390, from the scene, the phone view and Map view (both lend the scene), with a landscape scene frame. At both steps it holds the instruction and every button on the glass, inside the pane, whole, at least 44px tall, and the element five points across each hit. It also holds the picture's box to the picture's shape, the picture where it was at Next, ✓ Read both boxes under the point Next was pressed at, and the dashed box where the screen box was. Both boxes are read with real presses and each POST carries the dragged fractions; ✓ Read both boxes is pressed from the scene and Map view, No card box from the phone view. The same measurements, taken by a scratch driver on the unchanged page, fail at every landscape size (instruction and buttons not hit; the second press refused) and at 42px upright. test_dashboard 2084 (+671, the drawing on every screen), test_layout 4562, test_liveview 111 and test_lint 378 all pass, unchanged elsewhere: the non-drawing layouts, the six-second line's widths in the phone view, phone view and Map view. Fast lane: not mutation-tested.

**Under the verdict, "no pay read — box may cut it off" stood over Uber's navigation and Trip Planner for whole deliveries (the owner's snaps of 12 Nov, build cf10ded).** Five of the ten presses had it, over a turn arrow and a speed limit or the planner's stops, and READING THE CARD at every read of the same map, because the map's bar ("3 min · 1.1 mi", "Expected by") is a time and a distance with no payout, and neither screen is NOT_AN_OFFER (an add-on lands on top of either). The reader already typed every one of those reads (`uber.nav` 7, `uber.planner` 11 on that shift's counter) and threw the type away. `scan_pi.emit` now sends `screen` (OP.screen_type of the reading's words), and `noVerdictSaid` says "scanner running, no offer on screen" for a reading with no payout typed as a screen of an order taken (`uber.nav`, `uber.planner`, `uber.pickupNav`, `dd.deliver`, `dd.pickup`) — so the read after it is READING THE SCREEN, "no offer on screen · reading again". screen_type asks an offer's words first, so a card over the map that keeps any of them is typed as the card and keeps the hedge; the 8 Oct cut card and the corpus map text (which types as an offer) say what they said. Checks: test_dashboard (invented navigation and planner readings), test_scan_pi 2 (the type on the wire, a card typed as a card).
**The raw $/hr and $/mi had no fixed place on the card, and the raw rate sat under the headline in the verdict's colour (the owner, Nov 2026: "ensure that the essential raw $/hr and $/mile numbers always show clearly when scanning the cards"; the panel audit's Phase 1).** Measured at 1024x600 before: the headline was the net rate at 156px, the raw rate a 24px line under it, bold in the verdict colour beside a "net" line that repeated the headline (so on ACCEPT the brightest green under $23.8 was "$28.0/hr raw"), and $/mi one of four 24px boxes. The figures row stood at y = 327, 262, 332, 316 and 307 across a plain card, one with a notice, a pair, one moving and CHECK THE PAY, because the card was a centred column and a notice capped the headline at 96px; the labels, "/hr" and the address were `--muted` on the ACCEPT green at 2.68:1 and on the CLOSE CALL amber at 3.21:1. Now, on the rig's 1024x600 and larger beside the phone picture (the layout offers are read in), the figures row is RAW $/HR, $/MI, PAY, MINUTES, MILES at 34px over 20px labels, and the card is laid from the top in rows of one height (the word, the headline's 136px box, the one-line working, kept at its height when empty or withheld), so the row sits at y = 232 on every offer card: ACCEPT, CLOSE, PASS, DoorDash, three notices, stacked, moving, night and CHECK THE PAY alike; what varies (the address on two lines while moving, the pair line, the on-the-way line, the order in the car, the notices) goes under it, the notice last and scrolling. The headline keeps its 156px under a notice (the 96px cap is lifted there, not raised to 132: with the box fixed a smaller figure buys the notice nothing). Beside the scene picture (aiming) the card stays the centred column with its 96px cap, 18px address and 16px chips: its card is 476px, and at 132 and 22 the moving long-pickup pair ran its first chip and a long dropoff out of the card. The working is one plain line in the labels' colour, "−$2.10 car costs" (and the billed minutes when a pad makes them differ); the net line is gone. Both raw figures come from `card-words.js`, which lite's card loads too: `rawPerHour` is the scanner's `grossPerHour`, "--" with no minutes on the reading and on every withheld verdict (it is the same pay over the same time the reader refused); `rawPerMile` is pay ÷ miles at a tenth of a mile or more (journal.html's payPerMile), "--" for `milesUncertain` (CEILING · miles unreadable), no distance, and every doubt but `time`, as the panel's $/mi always was. Neither reaches a verdict, a colour or a rule (Settled: no $/mile rules); both are drawn in `--text`, 5.2:1 on the day green at the least. Labels on the green and amber fills are `--muted-on-fill` #dde7f1 (4.60 and 5.52:1; #c3cfdb at night, 5.62 and 6.18). Below 1000px wide or 560 tall the fifth box did not fit (388px of card beside the scene picture at 800x480, 208 on the hat) and a second row ran the pair card past its border, so there the row is the four it was and the raw $/hr leads the working line, where it always was on those panels. With it, from the same audit: a reading with an offer card's words and no payout to price — a payout the box cut (`clipped`), a payout with no time, or a deadline or a place with no payout — says **CHECK THE PHONE** with the reason under it in the card (it said WAITING FOR AN OFFER, the word over a blank phone, with the reason in 19px grey under the card), on lite too, in `card-words.js`'s words where lite had its own copy that knew two of the three; a time or a distance alone (the map's route chips, the zone prompt's wait) stays WAITING with the hedged line, so nothing that said CHECK before says less. Lite's fourth box printed the reading's net `perMile` whatever the state, about $43 a mile beside CHECK THE PAY on the decimal-slipped $136 card; it is now the full panel's raw $/mi, labelled $/mi, with raw $/hr beside it, both blanked as above, and its refused card wears the "?" the full panel's does. The unsettled mark after the verdict word is "…", not "?" ("?" is now the panel's "check this" alone: CHECK …, PAY ?); the reading's age is in the line's own grey and weight and moves in ten-second steps, "now" for the first ten ("just now" held for ten seconds took a letter of the held order beside it at 800x480 while moving). At 1024x600 beside the phone the address is 22px and the notice chips 19. Checks: test_dashboard (the raw figures on eleven cards at 1024x600 — value, 34px, 20px labels, 4.5:1 on the card's own fill, not the verdict's colour, the same line on every card, the verdict word and class each reading carries — the raw $/hr through the six doubts, lite's $/mi and raw $/hr equal to the panel's, CHECK THE PHONE on both panels and not over the map, the zone prompt, a taken screen or nothing); test_layout (`--muted-on-fill` and `--muted` against each fill, day and night; CHECK THE PHONE and its reason inside the card at 1024x600, 800x480 and 480x320 in both pictures); test_lite (`card-words.js` under node for every honesty rule, the raw figures and labels on every lite panel at 4.5:1, "--" on a refused card, the "?" mark, CHECK THE PHONE). Tests changed because they pinned the old place or words: the raw rate's slot (`.working .raw` → the figure or `.rawline`), the 1024x600 small type (22/20/34), the stops at the address size, the pair range now under the figures at 1024x600, the no-verdict line's reason now on the card for the CHECK THE PHONE readings, "CLOSE CALL ?" → "CLOSE CALL …", the age's weight and colour, "just now" → "now" for the card's age and "18s ago" → "10s ago", lite's "pay ?"/"min left" indices. Open: at 1024x600 the five-chip card's chips at 19px take more of the card than their sentences (131px to 93 beside the phone), so that one check stands for the other panels only; the 3.5" hat and the 800x480 keep the raw $/hr in the working line, hidden while moving below 1024x600 as the working always was; the status row's "✓0" keeps its tick until the owner answers the audit's Q4. Fast lane: not mutation-tested.
**The card took two thirds of the panel beside the phone, and what was on it still moved with what was up (the owner, Nov 2026: "The panel for the read off should roughly be half the display"; the panel audit's Phase 2 and the half of Phase 3 the owner kept).** Measured at 1024x600 before (build abead9f): beside the phone the picture's column was sized to the picture, x = 8–346, and the card took 354–1016, 662px; beside the scene picture it was already 500. Now the two columns are one width beside either picture, the card 500px (516–1016) and the picture's column 500 (8–508), and the status row and the bar of six run under both, as they did beside the scene: under a 500px card the 18px status row cut the NO NUCBOX chip, drew 📷 Snap 49px past its room and put the shift's median off the glass, and "⌖ reading…" was cut to "r…" in an 83px control. Five boxes of 34px figures over 20px labels do not fit across the 476px inside the card (RAW $/HR alone is about 110px of a 95px fifth; beside the scene picture, where the card was already this wide, the label took two lines and $14.00 touched $2.00), so the figures are two rows and not smaller ones: RAW $/HR and $/MI across the top, half the card each with each label beside its figure ("$28.0 RAW $/HR", 205px of 238), then PAY, MINUTES and MILES under, a third each, label under figure ($14.00 PAY side by side is 171px of 158); every figure 34px, every label 20. The card is one layout in fixed rows beside either picture, at 1024x600 and larger: the word in a 42px row, the headline in a box of the five-place figure's height (122px), the one-line working, the two rows of figures, the address; the raw $/hr and $/mi stand at y = 216, pay, minutes and miles at 256 and the address at 319 on every offer card — ACCEPT, CLOSE, PASS, DoorDash, three notices, stacked, moving, the pair and the notices moving, night, CHECK THE PAY and beside the scene picture alike — the raw figures at 5.21:1 on the day green, 6.24 on the amber, 13.15 on PASS, 10.53 on the refused card and 5.62 on the night green, their labels 4.60, 5.52, 6.77, 5.42 and 5.62. The headline is set by the card's width now, not the panel's height: 141px for a five-place figure where the 662px card had 156, one size on every card of five places, notice, pair or moving; a loss's six ("-$13.2") 117, as such a figure always went smaller (RATE_CHARS), in the same box, so nothing under it moves. The word goes up to 40px where its letters fit the card on one line (`--lchars`, set by setLabel and fitLabel: ACCEPT, PASS, CLOSE CALL and CHECK THE PAY 40, CHECK THE TIME 37; "? CHECK THE DISTANCE" would take 32), never a second line that would move the rows; between offers every word is one size, WAITING FOR AN OFFER's on one line (about 30px), so READING THE SCREEN after it moves nothing. What varies goes under the address, in the slot: the pair line, the on-the-way line, the order in the car, the notices last. Under an offer the notice's chips are folded from the end into a "+N" chip where the slot cannot hold them (showNotes: two rows parked, one while moving and the address takes two lines), never past the first, every sentence on its title and a tap away; scrolled, the cut chips were half a chip at the card's foot with nothing saying more were there. The pair line on this panel is short (stackCompact): "BOTH $21–33/hr · 40–62 min", the range at 24px in the card's own text, the minutes whole at 18, then "ceiling" when it is one, the ENDS chip, "with ① + ②" and the route link at 16, wrapping and never ellipsised; "with the one you have, over 40–62 min · beats finishing alone" and the on-time hint are on its title and a tap on the line away (`stackOpenAt`, twenty seconds) — on the 662px card the long form was already cut to "over 40–62 mi…". Still a range: an en dash and the dollar sign once for two ends above zero, " to " and both signs when either is a loss ("-$16 to $133/hr", as the long form writes it), one figure only where both ends round to one dollar, as the long form has it. Two of Phase 3: the Took prompt, two minutes after its card left the phone with no new card since, loses its "?" and its weight and takes a dashed outline (`old`, showTook), the age line kept — never hidden while an offer is on record, never marked, still one press, the bar still six controls (Settled: silence is never an accept; no seventh control); and in Map view between offers with an order in the car, the card keeps its column with the next stop ("Dropoff / 48 Kestrel Dr / $28.08 in car") and the map takes the picture's half, where `setBetween` gave the map the whole width and left the 15px "NO CARD UP · your order only" chip the only words about the job. Not done, by the owner's answers: no UBER/DD tag on the card (the app is being logged elsewhere), and no night dimming of the camera picture, which goes dark only when the phone is taken out. Given up for the room: the headline 156 to 141px; the phone picture 588px tall to 487 (three quarters of the panel, its 2x magnifier unchanged), for the status row and the bar under both columns; the address 22px to 18, as it always was beside the scene, because at 22 a long dropoff ("→ Old Merenna Rd & Tolcomb Bridge Rd, Ruswold") was cut on its own line moving; on the one moving form with the widest pair, the on-the-way line and a long pickup a line each, the slot has no row left for the notice, which gives way and scrolls (Open). 800x480 and the 3.5" hat keep their rules: nothing above is outside the 1000px block but the Took fade and Map view's next stop, which are every panel's. Checks: test_dashboard (the raw figures on fourteen cards, with the pair and the notices moving and a card beside the scene picture: the card 470–530px and the picture's column the other half, the raw figures on the top row and pay, minutes and miles under them, each row's line and each figure's size one across every card, nothing past the card's border, the headline one size on every five-place card and three times the figures, the word 32–40px, the short pair line and its title, every chip inside the card, a real notice first and "+N" counting the rest; the Took prompt at one minute and at two, faded with no "?", the age kept, still pressable, the bar unchanged); test_layout (the 1024x600 small type the same beside both pictures; the five chips folded to the first of them and "+N" at 1024x600; the pair range under the figures beside either picture; the on-time hint on the short line's title; the moving card's chips the parked card's in the same order and count). Tests changed because they pinned the old place or words: the headline's 156px under a notice (now one size across the cards, 130 or more), the address at 22 beside the phone and 18 beside the scene, the stops at the address's size, the phone filling 85% of the panel (75% at 1024x600 and up, the row above the status row and the bar), "Took $5.00? 2m ago" (now "Took $5.00 2m ago", faded; "1m ago" keeps its "?"), the pair range above the figures beside the scene picture and five chips at 1024x600. Fast lane: not mutation-tested.

**The voice said "close. 20 an hour." over a card that read CLOSE CALL $19.6 (the panel audit of Nov 2026, F14, PLAN 3.5).** `scan_pi.spoken` named the amber verdict "close" where the card and the page's own aria line (`announce`: "Close call, $19.6 an hour") say "close call", and it said `int(round(perHour))` where the card draws one decimal under $100 and whole dollars from there (live.html's and lite/lite.html's `rateText`). A driver looking at the road who hears one figure and glances at another has two to reconcile. **Now** it says "accept", "close call" or "pass" and the headline as drawn: `rate_said` takes the `perHour` emit() sends (rounded to the cent) and rounds it as `rateText` does, with Decimal and ROUND_HALF_UP on the float's exact value, because toFixed and Math.round take a tie upward and Python's round and '%.1f' take it to the even digit ($19.25 is drawn "$19.3"; '%.1f' said 19.2); a negative rate is said "minus". The doubt sentences are unchanged. When it speaks is unchanged: once per card, only when `locked` and `whole` and a verdict is ready, and nothing for silence; lite speaks through the same function. No verdict, state, rate or rule moves: only the words said over them. Not done: the optional spoken "check the phone" for CHECK THE PHONE's three readings. Those readings have no payout, and the accumulator keys a card on its payout, so "once per card" has nothing to hold it to — a glare frame between two reads would re-arm it — and its rule (`phoneSaid`) is card-words.js's, which the scanner would need a second copy of. Nor "ceiling" after an uncosted rate, which the plan offered as optional. Checks: rpi/test_scan_pi.py, the three priced lines changed to the card's words and figures ("accept. 31.4", "close call. 19.6", "pass. 8.0") and +1 (ten figures against what node prints for `rateText` over each: ties, 99.95 to "100.0", 100.5 to "101", a negative, a figure that rounds to the cent first). Fast lane: not mutation-tested.

**The status row showed two "…" buttons where 📷 Snap should be (the owner's screenshots of 17 Nov, 1024x600, build c05858f: "✓1 $26 · $12/hr an offer […] […]").** The rig's Chromium paints with DejaVu, which has no "📷" (U+1F4F7) and no colour emoji to fall back to, so the glyph took no room: idle the control was an empty outline, and mid-press — every snap's own screenshot is taken mid-press — it said " …" beside the "…" of #more. Asked of the font with fc-query, live.html paints four characters DejaVu Sans lacks: 📷, ⛶ (Map view's button, which the same screenshots show as a bare "Map"), ⌖ and ⤳. **Fixed for 📷 Snap:** the camera is an inline SVG in the text's colour, 1.25em wide — the 22.47px the emoji measured at 18px here — so the row's arithmetic is unchanged (38.5px against 38.47); its answers are the server's line after the icon, and its titles drop the emoji. Checks: test_dashboard +2 (every state of the control paints a drawn camera and only characters DejaVu Sans has, read off the font with fc-query), test_layout +2 at every panel that draws it (the camera drawn at its width and inside the control, no character past the BMP in its label); 2560 and 4816 in all. Open: ⛶, ⌖ and ⤳ on the other controls, which the owner did not ask about.

**The dropoff was cut off the end of the pickup's line over a card with room to spare under it, and the line under the card spoke the rig's language (the owner, Nov 2026, five changes from the evening's panel screenshots).** Measured at 1024x600 before (build c05858f): parked, the two ends shared the 18px line at y = 319, ellipsised as one, so "Pretend Wok Asian Kitchen (Fable Midtown/Make Tech S…" took the whole of it and the dropoff was not on the glass at all, over 110px of empty card on an ACCEPT with no notice; the line under the card read "now · after $0.30/mi costs · 3 legs · 8 reads"; the status row "✓1 $26 · $12/hr an offer"; nothing on the card said what the verdict was held to; and an Uber Boost+ card's "$2.93 Boost+ included", which the parser refuses as the pay (PAY_PART), was read for nothing else. Now, on the rig's own 1024x600 and larger: (1) the pickup on the first line and "→ " and the dropoff on the second, each ellipsised in its own line, parked as moving already was, at y = 316 and 338 on every offer card (the address 1px under the figures where it was 4: the second line cost the slot 22px, and a pair with the on-the-way line under it ran the card 2px past its foot; a tighter line at 1.1 put the glyphs' own box past the line's) — ACCEPT, CLOSE with notices, PASS, a ride's two legs (where the rider is picked up, where the trip ends: MV.ends), stacked, moving, CHECK THE PAY; the address is two lines' height whatever it names, so the slot under it starts at one place on every card that names a place, the notices at y = 365 where they were at 349, still folded to "+N" by measurement (showNotes), two rows of chips parked as before. Three or more names are the frames' union, not two ends (DoorDash's two stores and a town), and are not given the pickup's and dropoff's lines: they run on as one text and may wrap onto the second line, cut at its end (`.many`, line-clamp 2), where one line lost everything after the first name. 800x480 and the 3.5" hat keep their one line parked: with a pair line and the notices up there is no second row to give (their moving form already has a line each on the 800x480). (2) "incl. $2.93 Boost" (DoorDash: "incl. $2.00 Peak Pay") on the working line after the car costs, off a new parser field `boost` in both parsers (boost_of / boostOf, beside the Exclusive tag and away from PAY_PART): the amount in "$2.93 Boost+ included", "+$1.50 Boost+", "Boost +$3.00" and "+$2.00 Peak Pay", only with its cents read ("+$050 included" was fifty dollars twice), only from this card's own words, only below the payout, null where two lines disagree; cases.json +10, no expectation moved. Display only (card-words.js boostSaid): part of the PAY figure, never added to it, reaching no verdict, rate or rule, and blank on every withheld verdict, with no payout or no verdict. Not in the PAY box, which was asked: "PAY · $2.93 BOOST" is about 220px of the box's 158 at the labels' 20px, and a second line under the figures would move the address and the slot on every card for a figure few cards print; the working line is the one that says what the pay is made of and is one line's height on every card already. Where it would take that line onto a second row or past the card's edge it is not drawn (fitBoost): on the 800x480 and the hat it is drawn parked on these cards, and goes with the working line while moving, as the working always did there. (3) The status row is "1 taken · $26 · $12/hr": how many offers were marked taken (the Took button's own word for its presses, which the tick stood for), what they came to, and the shift's median, each its own piece. Those words put the median 44px further along the row than "✓10 $141 · -$17/hr" did (at 15px), and beside the longest connection line on the 800x480, on the hat and on a phone they took its digits off the glass, so where the words would be cut, or the row run past the panel's edge, the row draws the form it had, "✓10 $141 · -$17/hr an offer", instead — its figures first and its noun the part an ellipsis takes, where the words end on the figure and an ellipsis there ate 3px of the median (fitShift, tried in the words first whenever the row may have moved: on every message and tick, keyed so nothing is laid out again unless the connection line, the rig's note, 📷's answer or the panel's size changed); the row is one line's height in either form (`#shift { height: 1lh }`: ✓ is drawn from a fallback font a pixel taller); the whole line on its title and the "…" sheet keeps the offers page's day-header words, "✓ 1 for $26 net · $12/hr an offer · 14 offers · 1 set aside" (in "taken" it took the 3.5" hat's sheet a line further, off the glass beside the heat note). This answers the panel audit's Q4 ("✓0" kept its tick until then). (4) The line under the card is the reading's age alone ("now", "10s ago"), with the in-car line after it as before; the car costs per mile, the legs, the reads, the items and the tracker's note are the "…" sheet's line "this offer: after $0.30/mi costs · 3 legs · 8 reads", a press away on every panel — they were already put away moving, under an order in the car and on the hat. (5) "· target $25" after the verdict word, 18px in the labels' grey and weight (4.60:1 on the day green, the least of the fills), on ACCEPT, CLOSE CALL and PASS alike (card-words.js targetSaid, off the reading's own `target`), never on a withheld verdict or none. Drawn by the stylesheet off `data-target` (#verdictLabel::after), so the word's text, which `--lchars` counts, is the word alone and its size what it was; where the two do not fit on the word's one line the target is not drawn rather than the word shrunk or a second line moving every row (showTarget): at 1024x600 ACCEPT, PASS and a settled CLOSE CALL carry it and the unsettled "≈ CLOSE CALL …" (417px of the 476) does not; on the 800x480 and the hat ACCEPT and CLOSE CALL carry it at 16px where their line has the room. Lite, one card and no address: the boost after its target line under the rate, in the same words, left off where it would take the line to a second row (the ceiling sentence on the 3.5" panel, an upright phone); its target was already on that line ("target $25/hr · after $0.30/mi costs"), so (5) costs it nothing; no address lines (the card has none, and the 480x320 has about 20px to spare); no thread, timer or request added, each fit measured only when its words or the screen change. Nothing decides differently: the verdict, the rate, the colour and every figure are what the same card drew before (Settled: no $/mile rules, no floors). Given up: the address's second line is room the slot had, so the notices start 16px lower parked, and the widest parked form now shares the moving one's Open entry (no row left for its notice); the word moves left by half the target's width when the target is drawn. Not done: `boost` does not reach the panel from the rig yet — rpi/scan_pi.py's emit() lists the fields it sends and was being changed beside this (wip/payround2), so the one line `'boost': parsed.get('boost')` waits for that merge; until then the panel and lite draw it only for a reading that carries it. Checks: test_dashboard (four cards more at 1024x600 — a Boost+ ACCEPT with a long pickup and dropoff, the unsettled CLOSE CALL, a moving two-leg ride, DoorDash's three names with Peak Pay — the target's words, size and contrast, the word's line whole and on one line on every card, the target not drawn on the unsettled word, a refused card or with no target; the boost's words, the working line one height on every card, the boost card's headline, verdict and figures the plain card's; the two ends a line each with the arrow, at one place on every two-ended card, both long ends cut each in its own line, the address one height on every card naming a place, the union over two lines, the notices at one place; the line under every card the age alone and the sheet's "this offer:" line; the status row's words, the hat's row in the words or the tight form with the median on the glass, "an offer" on the title); test_layout (two drive forms, the format ACCEPT and the unsettled CLOSE CALL with the notices and the owner's long pickup, parked and moving at 1024x600, 800x480 and 480x320 in both pictures: whole, nothing cut, the word's line one row, the word its size, the target drawn on the rig's ACCEPT and not on its unsettled CLOSE CALL, the boost only on a working line of one row and drawn on the rig's panel; the steady row in the owner's words at every panel; the row fixture, the widest line the row draws at its narrowest, is that form, so 📷 Snap's measured room is unchanged); test_lite (boostSaid and targetSaid under node for every rule above, the boost after the target line at 1024x600 and 800x480, the line one row on every panel, none on the refused card). Tests changed because they pinned the old words or place: the status row's "✓N" short forms to "N taken", the hat's "/hr an offer" to the title, the diagnostics' `#detail .diag` (shown beside the age parked) to the line being the age alone and the tracker's note read off the sheet. Fast lane: not mutation-tested.

**With no frame on the rig, the panel asked for one 17 to 29 times a second for as long as it was open (the review of the pages).** The stills fallback chains: the next `/api/frame.jpg` is asked FRAME_GAP (30 ms) after the last one lands or fails, and a 404 — a rig with no frame file, the camera unplugged, the scanner not started — fails at once, so 30 ms was the whole gap. Measured on a served copy with no frame, the page throttled to a phone's speed (4x): 24.8 requests a second and the main thread busy 21.4% of the time (the reviewer's own trace sum gave about 36%). Fixed in live.html: each failure in a row doubles the gap, up to FRAME_GAP_DOWN (a second), so the picture is back within a second of the rig writing one; the first frame that lands sets it back to FRAME_GAP. Measured the same way: 0.9 a second and 1.8%. Checks: rpi/test_dashboard.py '[no frame] ...', three seconds of 404s then frames again: 50 to 90 asks before, at most 15 now, and at least 8 frames in the two seconds after. Mutations, the section run on its own against a served copy: the failures never counted (the old live.html) asked 87 times in the three seconds, and the count never reset on a frame drew 2 frames in the two seconds after — each fails its check.

**After the event stream reconnected, Took could still name the card recorded before the one that left the phone during the outage (b71405d; the review of the pages, Dec 2026).** /api/events replays the last reading, never the offer; the panel asked /api/status for the offer once, at load, and moved `onRecord` only on a message carrying one. A card recorded and gone while the stream was down (a server restart) left "Took $9.80?" over card A, and a press wrote `accepted` on A's row — a tick the journal cannot unwrite. live.html `reseedRecord`: every open after the first asks /api/status and seeds onRecord, recordAt and tookState as the load does; the mark, the failed write and the dropoff read reset only for a different id, through `freshRecord` (the stream's new-card reset moved into one function, so forgetDest's count stays six), so a reconnect over the same card keeps a mark made; an answer older than a stream message that moved the record meanwhile (`recordSeq`) is dropped. Checks: rpi/test_dashboard.py +3 (the load's card, card B after a reconnect and not A, a mark kept over a reconnect to the same card), and +1 since: a reconnect that brings a new card calls shiftSoon, as the stream's own new card does, so the status row counts the row the outage wrote (fails without it).

**A rate of 99.95 to 99.99 an hour printed "$100.0" and shrank the headline, and a pair end under fifty cents of loss printed "-$0" (b71405d; same review).** rateText in live.html, scan.js and ui.js asked whether a rate was wide before rounding it: six places against RATE_CHARS' five, the jump RATE_CHARS exists to stop; and the sign came off the unrounded number, so -0.04 was "-$0.0". live.html's `dollars` took its minus the same way and `compactRange` tested the unrounded ends: compactRange(-0.4, 12) was "-$0 to $12/hr". Each now rounds first and signs the rounded figure (ui.js's `money` too): "$100", "$0.0", "$0–12/hr". Checks: rpi/test_dashboard.py +3 (99.96 as "$100" at --chars 5, "$0 to $12/hr" at 800x480, "$0–12/hr" at 1024x600), rpi/test_scanjs.py +1 and rpi/test_keypad.py +1 (each page's rateText lifted out and run in node on 99.96, -99.96, -0.04 and three more).

**Lite's one big card kept its own rateText after that fix, so 99.96 still printed "$100.0" there and -0.04 "-$0.0" (the review of b71405d).** lite/lite.html carries a short copy of the rate and money formatting, its comment calling it "live.html's rateText"; b71405d rounded first in live.html, scan.js and ui.js and missed it, against CLAUDE.md's reason for lite being a mode (a fix reaches both the day it is made). Its `money` and live.html's put a minus on a printed zero too: -0.004 at two places was "-$0.00". Both pages now round the rate to the tenth before the width test and the sign, and sign money by what is printed, as ui.js does. Checks: rpi/test_lite.py +1 and rpi/test_dashboard.py +1, each lifting the page's functions out and running them in node (lite: 99.96 "$100", -0.04 "$0.0", -0.004 "$0.00" and seven more; live.html's money on five); without the change lite's prints "$100.0", "-$0.0", "-$0.00", "-$0" and live.html's "-$0.00", "-$0".

### The offers page

**The cost sweep's footnote read a two-sided test as a one-sided one, and
contradicted the table four lines above it.** `holds` is `target >= low &&
target <= high`, so a line can be too HIGH for a cheap mile and land inside once
the mile gets dearer. The note took the first rung where `holds` is false and
printed it as a ceiling — "your line is only inside the range while a mile costs
under about $0.15" — which is true only if `holds` never goes back. Swept over
the owner's own 1,166-offer week at every whole-dollar target from $5 to $45, it
contradicted the table it sits under at **34 of the 41 targets that render the
block**, in two ways:

| targets | n | what it printed | what the table said |
|---|---|---|---|
| $5–$15, $30–$45 | 27 | "under about $0.15" | **no rung holds at all**, $0.15 included |
| $16–$22 | 7 | "under about $0.15" | $0.45 and $0.60 hold, and at $20 so does the row marked **(yours)** |

$20 is the line the page itself recommends on that week, so the worst case is
the page telling a driver who took its advice to change the number it had just
given them. The owner's own $25 falls in the region where the old reading is
right, which is why it was never seen.

*No inequality, no interval, no assumption about the shape.* `Advice.costHolds`
returns the rates the line survives, the rates it does not, and which side the
driver's own rate falls, and the page lists them: "inside at $0.30, $0.45 and
$0.60 a mile and outside it at $0.15 and $0.22 — the $0.30 your rows use among
the first." True whatever the band does, including the shape that has no
cut-off to name at all: on a 60-row replay at half-hour spacing the line holds
at $0.15, fails at $0.22 and holds again at $0.30, $0.45 and $0.60.

*The fixture had to be found rather than written.* No existing window on the
offers page renders this block, because the ladder only appears when the
suggested line MOVES across the sweep — so the sentence had no page-level check
of any kind. Forty rows at fifteen-minute spacing is the smallest that both
renders it and reaches the failing shape; three-minute spacing leaves the advice
not READY and the block never appears, and seven hundred rows exceeds what the
browser driver's command line will take. Five checks on the page kill the old
sentence by name, and five mutations on `costHolds` are killed by the unit tests.

*And the fix broke the page twice before it worked.* The helper that joins the
rates was called `money`, which is the name of a page-wide formatter declared at
the top of `journal.html`; `var` hoists, so it shadowed the real one for the
whole function and emptied the entire advice block — nineteen checks, none of
them about the cost sweep, and no error in the console.

**A pairing's withheld claim was printed as its opposite.** "Beats finishing
what you have" is the one clause of a stacking answer stated flat, because it
is the only one that does not depend on the geography. `Advice.stack` returns
`sure` for it and that field had three meanings in two values: the claim made
and yes, the claim made and no, and the claim **withheld** because the offer
card printed no chargeable distance, so the pair's rate is a ceiling while the
rate it would be held against is net. `journal.html` read it as `sure ? 'yes,
even sharing no road at all' : 'no — the worst end is below finishing alone'`,
so every withheld pairing was told the opposite of what had been withheld. Of
the (held, gross-offer) pairs drawable from the owner's own week, **77.4% have
`worst >= alone`** — the printed "no" is false about three times in four.

`sure` is now `null` where the claim is withheld and the page has three
branches, the third naming the ceiling. Null and not a second field because
there is one question here and "not asked" is one of its answers; every reader
that tests it for truth — `live.html`'s ` · beats finishing alone`, the panel's
own line — keeps behaving as before, null being falsy. `server.js` recorded it
as `!!s.sure`, which flattened the three back to two on the way to disk, and
now stores the null. Rows written before this carry `false` for both and
nothing can separate them afterwards: the comparison it rests on is not in the
file. The check that pins it is three pairings in one feed, and it fails if any
two of them read alike.

**One row with a stamp no clock can read collapsed the whole page into "Cannot
reach the scanner".** The by-time-of-day pass has had a guard for such a row
since a card arrived stamped `1e20` — `Advice.blockOf` returns null and the row
is counted, not dropped. The day-of-week pass 70 lines below it never got one:
it walked `offers` itself and indexed `week[dayOf(r.at).getDay()]`, which is
`week[NaN]`, which is `undefined`, and the push threw. `render()` runs inside a
`.then()`, so the TypeError went to `load()`'s `.catch()` and the page painted
a positive claim about the network over a journal the server had read perfectly
and answered 200 with: headline, both charts, the week chart, "What you took",
the whole offer log and every caveat line gone, and **nothing in the console** —
no `pageerror`, no `unhandledrejection`.

It needs 14 or more distinct days in the window as well as the corrupt stamp,
which is why no fixture reached it: the existing `no clock` feed is four rows
three hours apart, so `enoughDays` is false and the pass never ran. Both passes
now read one list — the pass above keeps the rows it could place and the one
below walks those — so the readable/unreadable verdict is made once rather than
in two places that can drift. The count is named on both headings. The new feed
is the clean three-week one plus the poison row, and it must produce **the same
seven bars with the same medians and counts**, which is what makes it a check on
the row being skipped rather than on the page merely surviving.

**A failed range press left the three biggest figures on the page standing.**
The page is read over Tailscale from a machine in a car, so any range button can
land while the link is down. The handler for that clears the log, the charts,
the pairings, the search sentence, the headline and every caveat — and did not
touch `p25`, `p50` and `p75`, which are the largest type on the page and the
only thing above the fold. So the previous window's answer stood in full size
under "Cannot reach the scanner", unlabelled, to a question the driver had since
asked differently. The empty-window path has always set all three to `--`; this
handler was written separately and did not. The check presses a range button
with the next fetch rejected, and reads the figures before the press as its
control.

**The running-cost note counted the rows the page had just said it left out.**
`showCaveats` was handed `kept` — every row in the window — and its last note
describes the rows the FIGURES are made of. The note directly above it says how
many readings were "left out of the figures above", so the two sentences
disagreed by exactly that number: **26 of 1,166** on the owner's own week.

Not only the count. A set-aside row is the likeliest one to carry a different
cost per mile, because the keypad and the phone write zero where the rig writes
$0.30 — so a window of four net rates with one doubtful keypad row in it printed
"the figures above mix what offers paid before the car with what they paid after
it" over figures that mix nothing at all. It now gets `offers`. The fixture is
four counted rows at $0.30 and two set-aside at nothing, and on the old code it
produces that exact sentence.

**The Shop bar was half cards the card never called shop orders.** The chart is
meant to split on what the card called itself, and the paragraph above it says
so at length — "an item count is a fact about the OCR". The rule underneath was
`r.shop ? Shop : r.legs >= 2 ? Rides : (typeof r.shop === 'boolean' || r.items)
? Shop : Not stated`, and its `typeof` clause is unreachable: it needs `r.shop`
falsy AND a boolean, i.e. exactly `false`, which no writer can produce —
`rpi/journal.py` writes `True if parsed.get('shop') else None`,
`journal-client.js` writes `parsed.shop ? true : null`, and the parser emits
only `True` or `None`. Measured over the week: 1,133 rows with no shop field, 33
with a truthy one, **none with a false one**. So the clause that actually
decided it was `r.items`, the one thing the paragraph refuses to split on, and
`rate()`'s own comment records DoorDash printing "4 items" on a restaurant
pickup nobody shops for.

Measured on the replayed week: the shipped rule gave Rides 109 / Shop 49 (median
$12.42) / Not stated 982, and 26 of those 49 — **53% of the bar** — were
single-leg cards never called shop orders. That 49 is the same 4.2% of rows the
week's `items` figure counts, which is the cross-check that it was the item
count deciding. On the chip alone it is Rides 109 / Shop 23 ($11.05) / Not
stated 1,008. The dead clause is deleted and `r.items` with it.

**A refused window left the previous one's figures standing under the
refusal.** `showAdvice` has two exits: the ready one ends in
`showAdviceCost()`, and the not-ready one wrote the refusal, blanked the
working and returned — while leaving the section VISIBLE. So the ordinary
after-shift sequence put "not enough trips yet" on the glass with the last
range's wait table, line-set-against-line-kept sentence and "N% of the time
the car was empty" still underneath it, with nothing saying they belonged to a
different window. It calls `showAdviceCost(a)` on that path now, rather than
blanking the element, so one function owns what that section holds.

Pinned on the source, and that is the honest trade rather than the lazy one:
the sequence it guards is ready-then-refused, and no fixture in that suite can
produce it — the ones whose advice is ready are ready on every range and the
ones that refuse refuse on every range, so a browser check written over them
would pass with the line deleted. That is the shape of check this project
removes. `rpi/test_loop.py` makes the same trade for the same reason.

**The three biggest figures on the page did not say what they were figures
of.** "$11 · $15 · $20 /hr" under "quarter below · typical · quarter above"
are percentiles of every offer READ, which is a fact about the market and
reads exactly like a fact about the driver. 935 of the owner's 1,166 offers
are PASS and 31 were worked: the median of what was actually ticked is
**$30.20/hr against a typical offer of $15**. The same confusion was caught
once already one line down — "$21 TYPICAL" reading as a payout rather than a
rate — and fixed by attaching the unit to the figure. This is the other half:
the unit says `/hr` and the label now says of what. The check asks the MIDDLE
one specifically, because a noun on either wing while the figure in the centre
still reads "typical" leaves the misreading where it was — measured, by
mutating exactly that.

**The line got an apparatus; the other number in every verdict was never
checked once.** A verdict is (pay − miles × costPerMile) ÷ hours. This project
built `replay`, `bestAt`, a plateau, a stability test across six break
thresholds and leave-one-night-out validation to check the THRESHOLD, and has
three Settled entries refusing rules that lose to it. It never asked whether
the denominator's input is right. It is not measured — it is a seed:
`rpi/calibrate.py` sets a new config to 30c and its own comment calls that "a
petrol midsize with some depreciation in it", a figure the driver is expected
to edit. On the owner's week it is 30c on all 1,166 rows, which is what never
editing it looks like.

It matters because it moves the answer. `Advice.costLadder` re-scores the
window at half the driver's rate through double it, and on that week:

| a mile costs | line | range | the driver's $25 |
|---|---|---|---|
| $0.15 | $24 | $24–29 | inside |
| $0.22 | $21 | $21–27 | inside |
| **$0.30 (theirs)** | **$20** | **$20–25** | inside, at the top edge |
| $0.45 | $18 | $18–21 | **outside** |
| $0.60 | $16 | $16–20 | **outside** |

So "your line is right" is true *conditional on a number nobody measured*. The
page says so now, and only when the recommendation actually moves across the
sweep — on a week where it holds at every rate there is nothing to warn about.

The rate is read off the rows rather than asked for: every row carries the
deduction and the distance it was applied to, so it is already in the data.
Median, because one misread distance would otherwise move it. The sweep is
anchored on the driver's own rate rather than a fixed list — a table not
containing their number would be answering somebody else's question — and each
rate is re-scored THROUGH `usable()` rather than beside it, so a sweep can
never drift from the figure it is a sweep of.

*Two things the tests caught that the code claimed.* "A dearer mile can never
ask for a higher line" was asserted as arithmetic and is false: the replay
picks the best of a ladder of whole dollars, and lowering every rate can move
which rung wins either way. It held on the real week — $24, $21, $20, $18, $16
— and that is a fact about that week. And an explicit `if (!(mine > 0)) return
null` could not be made to fail: a null rate and a zero rate are both already
refused further down, so the branch went, and the behaviour it stated is
pinned against the outcome instead.

**The offers-page browser fixtures had reached exec()'s per-argument limit.** FEEDS was passed to node as one argv string: 127,286 bytes, against MAX_ARG_STRLEN of 131,072. One more feed (131,401) failed with "Argument list too long", and not one check ran. The driver now reads the fixtures from a file.

**The offers page printed the line kept as 'somewhere between' two ends that do not bound it.** Plan 4.4 withholds the too-picky / not-deciding instruction while 31 ticks cannot settle it. The first build printed the range as the ticked median and the all-cleared median ($30.20 and $24.90 on the real week), with 'the truth is somewhere between the two ends' under it. The driver took the ticks and SOME of the 191 unticked cleared cards. Measured with week.csv through Advice.advise, target $25, TZ=America/New_York: the median over the ticks plus any subset runs from $21.79 (the 24 cheapest added) to $36.02 (the 18 dearest), and $21.79 is on the other side of the $2 rule. Fix: Advice.ifCleared returns kept:{lo,hi} from a prefix/suffix scan (for fixed k the cheapest k give the lowest median, the dearest the highest), with ranks picked from two sorted lists. It is exact against brute force on 3,000 random markets, and 20,000 rows run in 11 ms. `agree` is asked of lo and hi. Trap: the empty clock is NOT bounded by its ends either, contrary to the verifier. runs() reads the ticks, so a taken job can join two runs and put the gap between them on the clock, and one cleared card lifts 48.3% to 48.7%. It is printed as its two named ends, never 'between'. Checks: '...the kept range at 31 ticks is the lowest and highest median any mix of the unticked cleared cards gives', 'the line kept runs from the cheapest mix … not between the two ends', '...and those are exactly the lowest and highest median any subset gives, on 400 small markets', '...and no sentence says the truth lies between the two ends'.

**The offers-page tick on a TICKED row was checked by nothing.** After plan 2.3 made the folded row's ✓ the control, every check pressed an unticked row. Drawing every tick unticked passed all 439 checks. On that page the driver's ticks vanished from the folded list, and a press on a ticked row re-posted accepted:true instead of unmarking. Fix: a pointer press on ticked row r3 asserts aria-pressed 'true' with class 'on', a post of {id, accepted:false}, and 'Unmarked as taken.'. Also, a refused mark no longer writes 'could not save' into the 52px ✓ (measured: 127px wide in the folded summary, under an aria-label still reading 'I took this'). The Undo bar says it with no Undo button, the aria-label says it, and the buttons are enabled again for a retry. Checks: 'a ticked row draws its tick pressed', '...and one press on it unmarks that row, and nothing else', 'a refused mark leaves the tick a ✓, the width it was', '...with no Undo offered for a mark never made', '...tells a screen reader too', '...and can be pressed again', '...with its Undo offered, after a refused mark hid it'.

**Nothing let the driver record a pass, so the ticks could only ever be a
sample.** 31 of 1,166 offers carried a tick, and a card passed on looked exactly
like a job taken and never ticked, so the advice had to range the line kept over
every mix of 191 unanswered cleared cards ($21.79 to $36.02, either side of where
it flips). "Close the shift" on the offers page lists a day's unanswered ACCEPT
and CLOSE CALL cards, parked, with Took and Passed posting `via: 'review'`; the
day is the log's own 4am day, and the counts it prints come from the same rule
the advice uses, so its total is the advice note's 191. A skeptic found three
faults in the first build: a night that ran past 4am left Saturday's 86 cards
(45%) unreachable (the section now steps to any day in the window); an old
panel's take-back, which sent `false`, folded as a pass (take-backs now send
`null`, and a `false` with no `via` folds as a take-back, because live.html never
reloads itself); and the row's distance was ellipsised away at 360px (it now
wraps). The app's end-of-session summary was not built: a row written on the
NucBox has no path back to the rig.

**A ✓ on the offers page now takes a RECENT card into the car, as ✓ Took on the panel would (the owner's decision of 19 Oct 2026).** "It will only map an order of the last card it scanned; offer cards can move very fast, making it easy to miss. Make it so I can map and scan from the offers page where the information is recorded, when I press the green check box that is already there." Until now the ✓ there (`via: 'offers'`) wrote the mark row and nothing else (the server review above: "Review ticks from the offers page ... no longer change the car"), so a card paged past on the phone could not be put in the car at all. **The rule (server.js offersTickHolds, two named checks):** `heldStillInForce` — the card's own hold would still be in force now had it been Took'd the moment it arrived (holdEnds from its arrival as cardArrivedAt keeps it, its own minutes × HOLD_OVERRUN + HOLD_GRACE_MS; no stated time is never in force) — and `noLaterTook` — no ✓ Took of ANOTHER card was pressed after it arrived (`tookPresses`, the last 16 Tooks of this process, and the `tookAt` of every order held, which survives a restart). Then it goes the panel Took's own path below the mark handler's `marked`: the hold from the card's reading AS THE SLOT HAD IT (`offerCards`, the last 120 cards' latest offer lines, process memory like the slot: pay, billed minutes, miles, cost, pickup, dropoff, `pickupLine`, app, deliverBy, the add-on flag, cardOf's fix and disc), acceptedAt the card's arrival, placeTook's replacement and add-on rules (carrying two off, a Took on another card replaces the trip, `by: 'replaced'`; an Uber add-on joins the trip in the car), Assemble.took and retryPool, and setHeld arming the GPS drop's end and pickup searches. Not built from the offers page's row: that is the journal's vote over every reading (bestReading) and carries no `pickupLine`, app, screen or `multiOrder`, so a hold built from it would arm what a Took on the same card would not; after a restart the tick records only. Anything else records only, as before, and the reply says why (`car.why`: `unseen`, `untimed`, `old`, `later`, `inCar` — the last for the order already in the car, which still rebuilds nothing). The ✓ taken back (or the page's Undo of a ✓) on an order in the car is Drop for that order, a drop row `by: 'offers'` (putDown), whoever took it. Settled stands: it is an explicit press on one named card, so it is not a silence read as an accept, and it names the card itself, so it is not Plan 2.1's hold on the previous card by timing; Close the shift's Took and Passed (`via: 'review'`) are unchanged. **Rows:** the mark row keeps `via: 'offers'` and gains `inCar: true` when it held (an add-on's keeps `addon`/`addonTo`); the order carries `tookOn: 'offers'` (holding.json, /api/status `holding`). tools/shift_report.py times such a mark as the Took; a ✓ that only recorded is still "marked taken on the offers page; never pressed in the car". **Panels:** told on the stream, `{holding, heldBy: 'offers'}` (and `orders` while carrying two), the shape a beat carries when what is held changes, so live.html is unchanged. **The page:** the bar under the list says what the ✓ did ("It is in the car now, as ✓ Took would put it.", "Recorded only: an order was taken after this card came up.", "... too long ago to be in the car now.", "Put down, as Drop would."), and the row of every order in the car, off /api/status, carries an "in car" tag in place of its other tags (a ticked row's summary at 360px already runs to its edge). Checks: rpi/test_server.py 943 → 957 ('[offers tick]': a recent card held from its own reading and dated from its arrival, its fields, the GPS drop armed by the server, `tookOn` and the slot left alone, the mark row, the reply, the stream, the take-back as a drop `by: 'offers'`, an unseen card, an old one, one after a later Took, one that came up after that Took replacing it, an add-on joining the trip and its row; the old "an offers-page Undo does not put it down" now says it does); rpi/test_offerspage.py 516 → 529 (the tag on the held row and no other, fitting at 1024x600 and 360x640 no worse than a ticked row without it with the ✓ still on top, and the bar's four sayings); tools/test_shift_report.py 129 → 131. Fast lane, with the owner on shift: not mutation-tested, and the full suite not run (lint, test_server, test_offerspage, test_shift_report were). Open: a restart forgets `offerCards`, so a card from before it records only; a card returned under its own id after paging is dated from its return, as cardArrivedAt dates it. Mutations (catch-up, 21 Oct): 16 run, 14 killed by name, 2 equivalent. 6 killed by the existing '[offers tick]' checks and test_shift_report's; 8 survived and are now killed by new ones: 'a card with no minutes records only, untimed', '...a card is timed by its billed minutes', 'a card nine cards back is dated from its own arrival' (past OFFER_ATS_MAX, so cardArrivedAt cannot stand in), 'a pass there on the order in the car puts it down like Drop', '...every panel is told on the stream that nothing is held', '...ticked again, it is back in the car: its own Took is not a later one', 'a card ticked after a later Took records only, that order put down since' (keepTookPress), and shift_report's '...`inCar` on a mark from anywhere but the offers page is no Took'. Equivalent, and simplified: heldStillInForce's `ends !== null` (offersTickHolds asks only of a card with minutes), and noLaterTook's read of the held orders' `tookAt` — every Took is in tookPresses, and after a restart offerCards is empty too, so no card asked about can have come up before a forgotten Took (the entry's "which survives a restart" bought nothing). test_server +7, test_shift_report +1. Mutations (catch-up, 21 Oct; journal.html's bar and tag only): 11 run, 9 killed by the existing checks (each saying of the bar, the holdId's `@` not stripped, the tag never repainted after a render, load() not asking the car — the driver hung in "in the car" — and the other tags not hidden, by the 360x640 fit check); 2 survived and are now killed by test_offerspage '[offers tick] the "in car" tag stands in place of the row's other tags, which come back once the order leaves the car' (never restored) and '[offers tick] ...and stands beside the ✓' (placed at the summary's end).

**An "In car" list at the top of the offers page, with Drop for each order (the owner's request of 20 Oct 2026: "keep it simple").** journal.html now opens on a small section listing the orders the server holds, off /api/status (`orders` while two are carried, else `holding`), the same fetch the rows' "in car" tag already made (askInCar): pay, app, the dropoff's street, "2 drops" for a batch, and the GPS drop's state in the panel's words ("● armed", "● armed by place", "at door", the first words of `endWhy`, "○ not armed"). One control per order, Drop, which is the panel's: with one order held the same bare POST /api/delivered as its Drop button (a drop row with no `by`), with two the order's holdId as the panel's chooser sends it (`by: 'chooser'`). Hidden when nothing is held; asked again on load() and after every press, no polling of its own. On the panel a tap on the in-car line (#heldLine, #heldLine2, or the card's last line under an offer) opens journal.html#incar, the page ▤ Offers opens, which scrolls to the section once it shows. Settled stands: no seventh bar control. While the driving form is up the first tap is the peek, as before (captured on the way down); a tap on the peeked card's in-car line opens the list. server.js: /api/status `holding` gains `app` (orders already had it). Checks: rpi/test_offerspage.py 529 → 545 (the line and its one Drop at 1024x600 and 360x640, no sideways scroll, Drop on top and 44px; Drop posts the bare POST and the section and the row's tag go; hidden with nothing held; end to end against a server restored over a holding.json: opened at #incar it shows the order near the top, Drop writes the drop row with no `by` and /api/status holds nothing); rpi/test_dashboard.py 1335 → 1337 (driving between offers the tap on the in-car line is the peek and goes nowhere; a second tap opens journal.html#incar). Fast lane: not mutation-tested, the full suite not run (lint, test_offerspage, test_dashboard, test_server were). Open: the list is not live while the page sits open; it refreshes on a range press or a Drop. Mutations (catch-up, 21 Oct): 16 run. live.html's tap: #heldLine left out and journal.html without #incar killed by '[in car list] ...a tap on the peeked card's in-car line opens the offers page'; `#detail .held` and #heldLine2 left out survived, now killed by test_dashboard '[in car list] under an offer a tap on the card's in-car line opens the offers page too' and '[in car list] with two in the car a tap on ②'s line opens the offers page too' (the navigation cancelled in the page, so the stage goes on). journal.html: 2 drops not said, the dropoff whole, the app left out, the holdId sent with one order, the section never hidden killed by the existing checks; by place, at the door, endWhy uncut, and (new) by street, each said wrong, survived or were new and are killed by test_offerspage '[in car list] four in the car: each line in the panel's words'; a bare Drop with two orders by '...Drop on one of them sends its holdId'; a refused Drop not said by '...and a Drop the server refuses says so'; the #incar scroll never made by '[in car list] opened at #incar with the page scrolled down, the section is scrolled to the top'.

**Every clock time on the offers page followed the browser's locale, and the owner's writes 24-hour (the owner, 2 Nov: "it would also be nice to have the 12 hr clock on the offers page").** journal.html wrote each row's time, the "ticked at" of an arrival, the review's first and last card and the run labels with `toLocaleTimeString(undefined, {hour, minute})`, and "Read at" with a bare `toLocaleString()`, so the locale chose the clock while the panel, the cards and the hour blocks (Advice.BLOCK_NAMES, "12–3pm") all speak AM/PM. Now one helper, `clock12` (hour12: true), for every one of them, and "Read at" the date and a 12-hour time with seconds. No hand-built HH:MM was on the page; the hour blocks were already 12-hour; sorts, keys and the 4am day boundary read the stamps, not the words. Checks: test_offerspage renders 'in the car' again in an en-GB browser (`in the car 24h`) and holds every row's time to "h:mm AM/PM", the same as the en-US page's; the review's expected clock now asks hour12.

**From the panel's Offers button there was no way to the Strategy tab (the owner, 7 Nov 2026: "How can I get to the strategy tab from the offers page?" ... "Yes add that, fast track to experimental").** journal.html linked the report as an 11px hint, "⌖ Where the good offers start", named for one tab of twenty and shown only where the server had a report of its own (a HEAD request for the report's page). The report is built and served on the NucBox (tools/places_nightly.sh), so on the rig — where the panel's Offers button opens the page — the link was always hidden. Now it is a row of its own under the top figures and their headline, 52px, "Strategy & places report", to `places/#strategy`. **Where it goes** is server.js `placesLink` (GET /api/placeslink, one function beside servePlaces, touching no other route): the server's own `places/` where PLACES_DIR has a report ('here'); else `NUCBOX_SITE`, a new optional setting ('setting'); else the address rpi/sync.py last reached, the `to` of the `.synced` stamp it writes beside the journal ('sync'). The last needs no new setting: the machine that keeps the copy is the one that builds and serves the report (places_nightly.sh reads its journal from that same server), and the stamp is written only by a sync that got through, so an address that never answered is never offered. **What leaves**: a URL's scheme, host, port and path, then `/places/#strategy`; a user:password in the address, a query and a fragment are dropped, SYNC_TOKEN is never read (it is in the sync unit, not the server's environment, and not in the stamp), and anything that is not http(s) is no link. The page sets the href as an attribute and only for its own `places/#strategy` or an http(s) address; a server from before the endpoint is asked the old way. Not done: the link from the rig opens only where the phone reaches the NucBox (the VPN the sync uses); nothing checks that from the page. Checks: rpi/test_offerspage.py 612 → 627 ('[report link]': each answer and their order, the password dropped, a non-http setting or stamp and a torn stamp no link; in Chromium at 360x640 the row shown on the NucBox and on the rig, saying so on the rig, hidden with nowhere to go, under the headline and above Targets, on the first screen, 52px, no sideways scroll). rpi/test_server.py's '[places]' check of the hidden row and its HEAD fallback still holds unchanged. Fast lane: not mutation-tested.

**Uber Pro's Gold tier wants a 25% acceptance rate, and nothing here counted acceptance or said which line keeps it (the owner, 15 Nov 2026: "see the optimal threshold of offers to accept that would make the most money and help me reach the 25% acceptance rating"; then Uber's own Acceptance rate screen: the share of the last 100 exclusive requests accepted, Trip Radar left out, all of them below 100, and a k/10 for the last ten).** **Now** `tools/strategy.js` has a sixth section (`goldOf`, `res.gold`, `goldLines`), worked once and printed in three places. *Requests*: Uber cards, one per offer id, not hidden, oldest first; left out and counted are DoorDash, Trip Radar (the reader's `screenType` says `tripRadar` and no Exclusive tag was read, since the pill sits behind ordinary cards too), Early look and reservations ("Be online by", "Reserve") — Uber's screen does not say whether it counts either, so each is its own number. An add-on is a request and is in, by the same rule. *The Exclusive tag* is a new parser field in both twins, `exclusive` (`exclusiveTag` / `exclusive_tag`): `true` for "Exclusive x" or the clipped "xclusive" (word-bounded), `'early'` for "Early look", else null; never on a DoorDash card; carried to the journal row by `rpi/journal.py row_for`; it feeds no pay, minutes, miles, verdict or rate, and the corpus is otherwise unchanged (four new cases). Its read rate on the Pi is unmeasured: 29 of 43 of one evening's Uber cards re-read here carried it, about 195 of 400 older re-reads, and most of those without it were ordinary cards whose tag sat above the crop or in the map — so a missing tag is unknown and counted, never "not exclusive", and the counted split (tagged / not read) is printed. *Accepted*: a Took (an order with its Took, or the fold's `accepted: true`) or an earnings trip matched to the card ("accepted on the phone, no Took"); silence stays "not accepted". *The rate* is over the newest 100, with its last ten and a trend, labelled "as the rig saw it": the rig misses cards and Uber counts what it sent. *Uber's own figures* (requests ≤ 100, accepted, declined, last 10; `uberFigures` refuses three that do not add up) are typed on the offers page or read off a screenshot of that screen (`earnings.js acceptanceScreen`: tesseract `--psm 4`, then `--psm 6` where that lost the box's right-hand figures, each figure from the first reading that has it, then checked: the sum, at most 100, the big percentage equal to accepted ÷ requests), and shown beside the rig's. *The path* is rolling-window arithmetic (`pathAhead`): for the next 10, 25, 50 and 100 requests the fewest accepts that put the window at the goal, from Uber's window assuming its old accepts drop out first (its order is not known here), or from the rig's window in the order it saw them; and "accepting at least 1 in 4 from here is at 25% after 100 more requests, whatever came before". *The line* is section 3's curve for Uber's cards alone, the panel's $/hr, never $/mi, with beside each line the share of the exclusive requests whose card was at it (an upper bound: a card at the line that came while an order was in the car could not always have been taken) and the share with the orders actually taken below it; the best line, the best that keeps the goal (of equal lines the higher), the $/hr of shift between them ("keeping 25% costs about $X/hr on this record"), or that the best line already keeps it; and, below the goal, what the Uber orders taken paid per hour on shift beside it. Every figure has its n and the curve's "thin" floor; every place says "the line that would have …", "not a rule", and "check Uber Pro's own terms". *Where*: the offers page's Gold card and its one line on Today (`/api/gold`, server.js `goldRoute`: `light` analysis — no resampling, held-out check or $/mi curve — over the last 90 days; `POST /api/gold` appends a `kind: 'gold'` row with the goal and Uber's figures, the newest the setting, synced rig to NucBox as every row; `POST /api/gold/shot` reads a picture and keeps nothing; the JSON door insists on application/json; shut under lite); the places report's Strategy tab (its lines, and "Uber acceptance — the line that keeps 25%" with every line's share, the setting read from `/api/gold`); and the end-of-shift report's `--strategy` (its lines, the setting off the journal's `gold` row, an order accepted on the phone handed over as an accept with no hold). strategy.js now reads a row's app off its text with the reader's `screenType` where the row and the caller name none, as the places report's `appOf` does. Descriptive: no verdict, state, target, band, panel line or live card reads any of it; the Settled entries on $/mile rules, payout floors and re-timing are answered by its using the curve's own $/hr and nothing else. Checks: tests/strategy.test.js 93 → 118 (the best line under 25% and a lower kept line, gap $3.83 by hand; a best line already at the goal; Took, folded, phone and add-on accepts; Trip Radar, Early look, DoorDash, a reservation and an untagged card; 100 with 5 accepted needing 25 of the next 25 in the worst case and 20 by the rig's order; typed figures and the 1-in-4 sentence; a thin record), tests/earnings.test.js 220 → 227 and rpi/test_earnings.py 17 → 20 (an invented screen drawn by `rpi/testearnings.py acceptance_screen`, at two sizes and one whose k/10 tesseract reads "2/110", through the real tesseract), parser corpus +4 cases (js 1740 → 1756, python 1828 → 1844), test_server '[gold]' +17 (rpi/testgold.py's invented four evenings; typed, refused, forgotten, a screenshot read and nothing kept), test_offerspage '[gold]' +10 (the card and its Today line in Chromium off a strategy.js answer to rpi/testgold.py), tests/placesreport.test.js 398 → 402, tools/test_shift_report.py 283 → 286, rpi/test_lite.py 645 → 649. Invented throughout; the owner's figures are not in the repository. Not mutation-tested.

**The offers page was one scroll of twenty-odd headings, and the Gold card made it one more (the owner, 15 Nov 2026: "consider improved ways to lay out the offers page for organizing all the new information neatly that is easy to read and understand, as well as visually pleasing").** **Now** `journal.html` is five tabs by what each section is for, under the range buttons, in a sticky row (`#tabs`): **Today** (in car, today's shift link, the three figures and their headline, the report's link, the Gold line, Close the shift, Targets), **Offers** (the search, the chips and every offer), **Money** (what the app paid, card against what it took, the order records), **Strategy** (the Gold card, where to draw the line, time of day, rides and shop orders, the week, what you took, the four $/mi and measured-time tables), **Runs** (runs of scanning, second jobs, restaurant waits) — and **All**, every group in that order, which is the old page. Each tab has its address (`#today` … `#all`) and a section's own address opens its tab (`#incar` from the panel's in-car line, `#gold`, `#earnings`); the last tab pressed is remembered in localStorage, read and written inside try/catch, so a browser that refuses it gets Today. Each loose section is now a card (the existing panel colour, border and radius of `.advice` and `#earnings`) with a one-line summary in plain words under its heading where it had no lead of its own; a card whose heading is hidden in this range is hidden with it (`:has`). The four $/mi tables fold under "The table" (open in All). The log's day headers stick under the tabs. Moved, not cut: every line of the old page is in the new one bar `<main>`'s own tag (checked by diff), and the caveats stay under every tab. Measured in Chromium against rpi/testgold.py's invented journal at 390x844, 1280x800 and the panel's 1024x600 (screenshots looked at and not kept): no tab scrolls sideways, the tabs are 44px or more and stay at the top of the glass. **Tests changed for position, not content**: the offers-page drivers and test_layout's page load now open `journal.html#all`, the whole page in one scroll as before, because their checks press and measure sections across every group (a tab hides the rest); the `#incar` driver is unchanged. Checks: rpi/test_offerspage.py 658 → 676 ('[tabs]': every heading in one tab and where, the page opening on Today, what each tab shows and hides, the addresses, the Gold line opening Strategy, the tab remembered, localStorage refused, the panel's Offers link at 1024x600 and a phone with no sideways scroll), rpi/test_layout.py all 4634 passing on `#all`. Not done: the tab a page opens on is per browser, so the rig's panel and the NucBox remember their own. Not mutation-tested.

**Which app a card came from was on the offer line and in no journal row, so the offers page's per-app tables filed every offer as "other" (the owner, Nov 2026: "no need to display the tag but take note of it in the logged information from the ocr scan").** The audit, writer by writer. The offer line (`scan_pi.emit_offer`) has carried `app` off `OP.screen_type` since the two-orders work, and from it the hold, the order row (`orderRow`), the earnings-matched order on the offers page and the delivered row all had it. The offer row itself never did: `rpi/journal.py row_for` wrote no such key, nor did the phone's scanner's row (`journal-client.js`), and the pair row named no app for either card. So server.js's `perMileSeen`, `cardVsReal`, `realByPerMile` and `refigured`, and `takenRuns`' app, read `o.app` off rows that never had it, every one "other", while `tools/strategy.js` and `tools/places_report.js` worked the app out again from the row's `text`. **Now** the offer row says `app`: `'uber'`, `'doordash'`, or null when the reader's own typing of the card's text is 'unknown' (a lone "$7.09 34 min total" is on both apps' cards; 17 of the corpus's 438 texts with a payout type 'unknown', each a fragment with neither app's own words in it). One function, `card_app`, writes the row and the offer line, so the file and the order in the car cannot name two apps for one card. The phone's scanner row asks the same of `OfferParser.screenType`; a keypad row has no text and says null. The pair row says `app` for the offer and for each order in the car. Rows from before the field: server.js `rowApp` reads the app off the row's own `text` on the copy the offers fold hands out (the reading the tools already used; `text` and the flattened text give the same app on all 438), a row that says null keeps null, and no text is null; offer-parser.js is required only when such a row turns up, so a journal the rig has always written it into never loads the parser on the server (lite). The CSV has an `app` column after `at`. Nothing on the panel card shows it, as asked; the offers page's per-app tables now split by it, unchanged themselves. Nothing that decides a verdict or a payout reads it. Checks: rpi/test_journal.py +2 (an Uber card's rows say uber, a DoorDash stops card's doordash, a total both apps print None, through the real accumulator and OfferLog), rpi/test_sync.py +8 (those rows synced to a real far end: stored as written, served by /api/journal with their apps, the same three with the key removed derived to the same answers, a typed row and a said-null row null, and the CSV's column), rpi/test_scanjs.py +4 (the phone's row of an Uber card, a DoorDash card, a bare total, a typed offer), rpi/test_server.py +1 (a pair row names an Uber order in the car and a DoorDash offer; the scanner fixture's offer lines now carry `app`), and test_server's fold harness grabs `rowApp` and `withApp` with the fold it already grabbed. Open: `SCREEN_DD_OFFER` takes "Customer dropoff" as DoorDash's, and a shared case calls a card with Uber's "(incl. tip)" and "min (mi) total" over "Customer dropoff" Uber's; it types as `dd.offer`, so such a card is noted doordash, as the offer line and the hold already had it. Left as the reader decides, since the order of the recognisers is measured and changing it moves attribution with two orders held. Fast lane: not mutation-tested.

**What the app paid could be read a day at a time and never across weeks, so a wrong match or a short read hid among the days (the owner, Nov 2026: "how can I know it is correctly parsed and matched", and what offers really paid).** **Now** the Money tab's "What the app paid" box opens with "Paid against the card, across the range", shown only when the range pressed holds a matched trip: `earnings.js rangeSummary(entries, records, {from, to})`, pure and exported, over the trips and order records the page already holds (no endpoint, nothing sent; earnings.js fetched by the page the first time there is something to sum, as trends.js is). *Coverage first, per app:* orders taken are records whose Took stands (the panel's and the offers page's untick left out; a run rebuilt from took rows counted); a trip matched to a card never Took'd is counted apart, never as taken (Settled: silence is never an accept); then needs-you and no-order trips, and the matched trips not compared (canceled, tip processing, an amount guessed, no card pay); DoorDash said unread; "Thin" in bold where under half the orders taken have a trip (`COVER_THIN`) or under five could be compared (`THIN_N`). *Then the figures:* cards against paid in all; paid less card per trip, median, and P10/P90 from ten trips (`SPREAD_MIN`, R's type 7), in dollars and as a share of the card; more / as carded / less, as carded within one cent (`EVEN_CENTS`: both figures are printed to the cent and Uber's total is its parts each rounded, so a cent is rounding; the day view's exact "as carded" is unchanged); tips over the trips whose screen printed one, those that printed none counted beside; each "check this match" past half the card and $3, or past $10 whatever the card (`CHECK_SHARE`, `CHECK_MIN`, `CHECK_ABS`: the card already carries the tip offered, so a right match moves by what the tip changed, and these are past that), with a press that opens its offer's row; and a week per row on the driver's 4am day, Monday first, as Uber's pay week runs. Figures and offer ids only: no place or text. Descriptive: nothing reads it but the page. Checks: tests/earnings.test.js 250 → 267 (coverage counts, the cent band at ±1 and ±2, the check bands at exactly half and exactly $10, Monday 3:30am in the week before and 4am in the next, the clocks going back on 1 Nov, a range from Monday 4am said thin, the app split), each band and rule mutation-tested to a named failure.

**Every offer of the 17 Nov evening was in the figures at its Boost+ amount, and stayed there after the reader learned better.** The rows hold the reader's text, and under the reader as it is now (c05858f and the label stretch) a row whose text held only "$1.68 Boost+ included" has no payout, and one whose largest figure was a chip under the label has its headline instead; the fold kept the stored figure in every per-hour line, the strategy tab and the Gold card. **Read again at read time (server.js withPay),** as rowApp reads the app, never rewriting the journal: a row whose text could have moved ("included" in it, or a dollar figure after a headline label) is parsed again, once per text per process; a different payout is shown with its rates worked out again over the row's own billed minutes, cost and target, marked `corrected: {from, to, why}`; no payout takes the labelled headline the same offer's other readings held (their `text` and every frame in `scans`, the same minutes, the commonest) and otherwise marks the row `payUnread`, set aside (`suspect`, doubt 'unread', no rate) so Advice.trustworthy keeps it out of the medians, the strategy tab and Gold. Rows the rig corrected itself, rows written under the label stretch (`payLabelled` on the row, from this build) and typed rows are left as they are, so a lite rig's server never loads the parser for its own rows. The offers page says it small beside the payout: "pay re-read: was $1.68", "pay unread (read as $1.68)", the reason on the title, a sentence for the set-aside row and "Read before as" in its details. Checks: test_server +10, test_offerspage +8, test_sync (the correction rows and a boost-only row over the sync to the NUC's fold) within its +6.

**Three months of offers had no view of how they moved: a Trends tab now draws every offer in the range, not the newest 5,000 (the owner, Nov 2026, report-only).** `trends.js` (one file for both ends) and `GET /api/trends` (server.js `trendsOut`). The tab could not be built on `/api/journal`'s answer: it is capped at 5,000 for the list's sake (Settled, "The journal read", keeps that cap and adds none) and carries every offer's text and scans, 14.6 MB for All at the cap, so a trend over the owner's ~11,900 offers would have been the newest 5,000 of them. `/api/trends` sends the fold's own offers (rowApp's app, withPay's corrected pay, clock, floor and hidden rules as /api/journal) uncapped, as seven short columns with no text, place or position: 12,500 synthetic offers in 426 kB, 169 ms cold and 35 ms warm on the fold's cache, plus the runs of scanning (`Advice.runs` over `Advice.usable`, as showRuns). The page asks for it, and loads trends.js, only while Trends or All is shown and never for Today, so its own load is unchanged; drawn in 1.4 s at 1280 px and 1.5 s at 390 px on that journal, no sideways scroll. **What it shows**, by day or by week: the median of pay, $/hr, $/mi, minutes or miles with the middle half as a band, a line per app where the app is known, offer counts as bars, a press listing that day's offers on the Offers tab (a `trends:day` event; the list says when the day is not among the 5,000 it holds); hour of day (4am first) for all days, weekdays or weekends and this month against last; weekday × hour; good offers (the row's own target) per hour online; pay P25/P50/P75/P90; median minutes and miles; pay against miles by month and a weekly rate card per app (least squares pay = base + a·min + b·mi, the price of a 20-minute 5-mile trip, a seeded 200-draw bootstrap interval, "too thin" under 30 offers or at minutes-miles r² over 0.95); two periods side by side with n; a calendar; app and boost share (boost only over rows carrying the field, none yet); a data-quality strip (suspect for another reason, pay re-read, pay unread, which do not overlap); daily or weekly and hourly CSVs. An offer is counted once per id, the newest copy; money only over `Advice.trustworthy` rows, a "pay unread" row refused by name too, both still counted in the bars and the strip. **The grid's floor and shade were set together** (the heat-map entry's lesson): no band, a cell shaded only where its 99% order-statistic interval clears the range's median, at 30 offers on 2 driver days; the simulated table is in trends.js's header (no effect: under 1% at every n; a real +$3/hr: 50% at 30, 90% at 60); at 95% it was 4%, seven cells of 168 by chance. Values are printed in every cell; under the floor "n=". Settled holds: descriptive only, $/mi read, nothing tunes the line to an hour or a weekday. Lite refuses `/api/trends` (404, `lite: true`) and the page drops the tab. Checks: tests/trends.test.js (new, 45: distinct ids, the corrected-pay and suspect exclusions, the 4am day, hourly, weekly, the grid's shade and floor, a no-effect run of 400 cells, the rate card recovering 2.50 + 0.20/min + 0.60/mi, the thin and collinear weeks, the endpoint uncapped past 5,000 with no place in it, 7 days an honest span, lite refused, 12,500 offers summed in under 3 s). Not mutation-tested.

**A selective driver's Trends tab drew the median, which barely moves when you take the best offers: the tab now reads by percentile against one fixed ruler (the owner, Nov 2026, report-only; Trends round two).** `trends.js`, `journal.html`, `tests/trends.test.js`. The owner takes the top of what comes, so the median $/hr every chart showed hid what they choose by. **The ruler**: "good" is the top 10, 20, 30 or 50% of the range's own $/hr (20% unless the viewer picks another, kept per browser in try/catch storage), worked out once over the range pressed (`ruler`) and printed as one dollar line ("Good = top 20% of this range: ≥ $22.20/hr"); every cell, hour, day and week is counted against that figure, so an old day compares fairly with a new one. The good-per-hour-online chart moved to it too: round one counted each row against its own target at the time, and the target moved over the weeks, so two days were weighed against different lines. It is a reading ruler: it reaches no verdict, target, panel, rig, scan_pi or rule, the server takes no ruler (the same answer with or without `top=`), and a check fails if `advice.js`, `server.js`, `live.html`, `ui.js` or `rpi/scan_pi.py` ever names it. **One switch** — Median · P75 · P90 · Good/hr online — drives the weekday × hour grid, the hour of day and the calendar. A quantile is shaded only where its 99% order-statistic interval (`quantRanks`, binomial ranks at p; at 1/2 exactly round one's ranks) clears the same quantile of the range, at the round-one floor, and only where both ranks exist inside 1..n: a P90 has no upper rank under 51 offers, so a thinner P90 cell stays grey. Good/hr online is good offers over the minutes the rig was scanning in that weekday and clock hour (`onlinePieces`: runs cut at every clock hour by the minutes in each, each slice on its own driver day, so a run across 4am puts its 3am half on the night before). **A plain Poisson interval shaded by chance** 4-10% of no-effect cells once nights swing as the owner's do (simulated: 6 good an hour, a 40% night-to-night spread); it is now widened by the record's own overdispersion (`dispersion`, Pearson chi-square over each cell's nights, phi never under 1), which holds 1.0% from 2 hours on 2 nights and costs almost nothing when nights do not swing (phi 1.03-1.09). So the floor is 2 hours online on 2 driver days — phi cannot be measured off one night — and the table is in trends.js's header; a calendar tile, one day, takes the plain interval at 2 hours, because the day's own swing is what a tile asks about. **The calendar** is week rows, Monday to Sunday, so a weekday lines up down its column, with month names, each week's pooled figure in a last column, and "Nov so far … · Oct …" with n under it; tapping a day still narrows the Offers list. **A cell pressed** (or Enter on it) opens one panel under the grid, closed by × or Esc with focus handed back: every money offer's $/hr as a dot strip with the ruler drawn and the driver's ticked takes ringed, Uber and DoorDash apart, P50/P75/P90, the best five (pay, minutes, miles, app, when), and the cell's figure week by week. A take is the fold's `accepted === true` only, sent as one more bit in the flags column (a pass, a tick taken back and silence are not takes); the answer is still seven columns with no text, place or position. The tab is three sections: When to drive; How it's changing (each day, pay spread, two periods, app and boost share); Shape of offers and data quality folded in a closed `<details>`; every round-one id kept. Lite still refuses `/api/trends`. Checks: tests/trends.test.js 45 → 86 (hand-worked ranks n=10 median, n=20 P75, n=10 P90 with no top; the 51-offer P90 edge; mirrored ranks; the Garwood interval; runs across midnight and 4am; the ruler at $80.20 over $1-$100 and its fixed use across two weeks; a P90 cell of 60 shaded where one of 40 stays grey; good/hr above and below, 1.5 h on three nights grey; 300 no-effect cells under a 40% swing; the week rows and month labels; the cell's figures-only fields; the take bit through a real server). On an invented six-week journal at 1280 and 390 px, no sideways scroll and no script error. Not mutation-tested; not yet looked at on the real journal, so no figure of the owner's is recorded.

**What the hours earned, the rig switched off, and two periods cell by cell could not be read off the Trends tab at all: round three adds them, each shaded by an interval that was simulated before it was chosen (the owner, Nov 2026, report-only; Trends round three).** `trends.js`, `journal.html`, `server.js` (`trendsOut`), `tests/trends.test.js`, `rpi/test_offerspage.py`, `rpi/test_lite.py`, `rpi/test_layout.py`. **Earned/hr online** is a fifth choice on the metric switch (grid, hour chart, calendar, cell panel): the card's pay of the offers ticked taken (the taken bit only; silence is never an accept, so it is a floor) over every minute online in the cell, waiting included, a take whose pay was not trusted counted as unpaid. The card's pay, not the matched "paid": that match lives on the Money tab over `/api/earnings` with offer ids `/api/trends` does not carry, and the note says so. **Net** takes off each take's miles at ONE cost per mile, the rig's own setting as its newest offer carries it (`costPerMile`, a number, now in `/api/trends`: off the journal rather than `/api/settings` so the NucBox's copy, with no scanner, still knows it); with none on any row the Net chip is not offered and the page says why — no figure is chosen for the driver, and it is a cost the driver set, not a $/mi rule. *Its interval:* the brief suggested a bootstrap over driver days; simulated first (one-hour nights, a take an hour, a 40% night-to-night swing, pay log-normal around $12), it shaded 51.6% of no-effect cells at two nights and 6.6% at ten, because two nights can only bootstrap to the span between them and a cell with no take bootstraps to [0, 0]. Refused. It is Fay and Feuer's gamma interval for a weighted Poisson sum (each take weighted by its pay, Tiwari's mean take for the upper end; with every weight 1 it is the Garwood interval), widened by phi off the takes' own swing: 0.2-0.9% at every row, so the floor is good/hr's own, 2 hours on 2 driver days. The honest cost is power (1-7% at +50%): takes are few. **A good offer about every N min** (60 over good per hour, the same floor; "too little time" under it, "no good offer in N h" where that much held none) in the cell panel, the grid's and the calendar's titles. **Which app brought the good offers**: Uber and DoorDash counts and shares in the cell panel, and one row under the grid (a share from 10 good offers with a known app, the count under that). **Off is hatched**, apart from quiet: a cell, tile or square with no minute online and no card says "off" in its title; a quiet hour is grey with its figure. **An hour x date timeline** after the calendar: rows of driver days, weeks (Monday 4am) or months (driver day), newest at the top, the 24 clock hours 4am first, every square pooled by the grid's own rules (`poolCell` over a table of day-hour slices, which the grid now uses too, every round-two check unchanged) — so a single day-hour is never shaded, a tint by minutes online with its figure in its title, and weeks and months pool enough to shade; its own box scrolls sideways at 390 px, opening on the first hour with anything in it; a square opens the cell panel for its date(s) and hour. **Compare mode**: Compare with two date periods draws both on the hour chart (A dashed, B solid) and gives the grid a "B vs A" view, per cell B minus A, shaded only where both sides meet the floor and the difference clears 99% — quantiles as two order-statistic intervals at 6.85% a side that must not overlap; good/hr by the exact conditional test of two Poisson rates on k/phi (a plain one shaded 5% by chance); earned/hr as two widened gamma intervals at 6.85% that must not overlap. Simulated nulls 0.0-0.8% in every row (trends.js's header has the tables); "Leave compare" ends it, and Weekdays vs weekends keeps the table only. **One weekday over the weeks** (chips Mon..Sun): each such day's P90 $/hr, good/hr and earned/hr (gross) as three small charts with hours online under them, off days no point, a press listing the day's offers. **Month thirds** (1-10, 11-20, 21-end) under the calendar, shaded only once every third holds days of 3 months. **The Strategy tab**: on the full rig its three-hour blocks and weekday chart give way to "When to drive → Trends", which opens Trends on the same range; lite keeps both (it refuses `/api/trends`, so they are its only time view), told apart by `/api/lite`, which was already answered in both modes — nothing changes until it says `lite: false`. The two cards are still drawn when hidden, so the checks that hold their counting still read them. **Your line**: the current target as one dashed level across the hour chart on the $/hr quantiles, never per hour (Settled) and not on earned/hr, which is pay over time online and not the figure the line is held to. Nothing new runs on lite: the tab is never loaded there. Checks: tests/trends.test.js 86 → 125 (a take gross, net, unpaid and with no miles; earnCI against Garwood and its zero-take upper end; Clopper-Pearson 5 of 10 and 0 of 10 at 95% by hand; earned at $40 gross and $35 net by hand, gross when net is asked with no cost per mile; 1.75 h on two nights and 2.5 h on one day under the floor; a no-take cell not shaded; waits of 30 and 45 min; app share 71%; off against quiet in four figures; a run across Monday 4am split between two weeks; the 1 Nov run of five hours with its doubled 1am square; 0 of 224 no-difference cells shaded across four figures; a real difference shaded, both sides under the floor left grey; thirds ungated at two months and gated at three; the server's `costPerMile`), rpi/test_offerspage.py's [tabs] (Strategy shows the line, not the charts, on the full rig), rpi/test_lite.py (the page's /api/lite seam, and in a browser both ways); rpi/test_layout.py measures the two Strategy charts shown, as lite draws them. On an invented eight-week journal at 1280 and 390 px, no sideways scroll and no script error. Not mutation-tested; not yet run on the real journal, so no figure of the owner's is recorded.

**Section 3 of the Strategy tab said what holding out for a line would have paid, and nothing said what the owner's own holding out did — which good offers were taken and what came after the ones let go (the owner, Nov 2026, report-only; the reporting work's third round).** `tools/strategy.js` (`passedOf`, `passedLines`, `onlineClock`), `tools/places_report.js` (`PASSED_PART`), `tests/strategy.test.js`, `tests/placesreport.test.js`. An extension of the accept-threshold curve, not a second analysis: the same offers (each id once, trusted, rated), the same shift and the same holds, drawn under the curve's points on the places report's Strategy tab, where section 3 is drawn, with two lines in the plain words both reports print. *Good* is the offers page's Trends ruler, `trends.js` `ruler` itself (strategy.js now requires trends.js, as it already required advice.js and earnings.js): the top 20% of the window's own panel $/hr as one dollar figure, held fixed across days and blocks, with 10, 30 and 50% in a folded table beside it. *Taken* is a take on the record only — a Took or the folded row's own `accepted: true` (acceptedIds' 'took'); a card nobody answered for is let go, never taken; a trip Uber's earnings screen matched with no Took is counted apart as "on the phone" and is neither. *Busy* is the mark this file already made for section 3 (`counts.held`): seen inside an order's hold, Took to its end however it ended, or an Uber add-on (it only comes with a trip in the car); a take is checked first, so a card taken while carrying is a stack, taken, not busy (advice.js `busy`'s `stacked` lesson). The hedge stands as advice.js wrote it: an order never Took'd leaves its cards reading free, and the page says so. Let go is split into marked passed (`accepted: false`) and no answer. *The wait* runs from a card let go to the next good card that was not busy, and to the next take of any $/hr, in minutes ONLINE: over section 3's own runs by prefix sums (`onlineClock`), so a stretch with the rig off adds nothing and is counted ("30 of 532 waits ran across such a stretch" on the invented journal), while a run across 4am is one sitting and counts straight through; a wait with no good card after it is open and in no median. Median and P75 only from section 1's ten, the n always. Said as history: "When you let one go with nothing in the car, the next good one came after a median N min online"; no line says which card to take or let go, and the blocks are rows of a table, tuned to nothing. Not worked out in `light` (the offers page's `/api/gold`, asked on every load, draws none of it). Checks: tests/strategy.test.js 118 → 132 (a hand-worked night of ten good cards: the $14 ruler from 40 x $10 and 10 x $30; 2 taken, 3 busy — two in holds, one an add-on — 5 let go, 1 marked; the blocks; waits of 20, 30 straight across 4am, 38, and 12 across a thirteen-hour rig-off night where the clock would say 13 h; takes 20, 80, 50, 12; the online clock by itself; with a ✓ and its Took removed the card and the one in its hold are let go; a card taken in another's hold is taken; the phone's accept counted apart; the four rulers; the words, and nothing in them telling anyone what to do), tests/placesreport.test.js 461 → 464 (one computation, under the curve and ahead of the slices, the meanings said). On an invented five-week journal at 1280 and 390 px, no sideways scroll and no script error. Not yet run on the real journal, so no figure of the owner's is recorded.

**A week could only be read across the Trends tab's charts one at a time; the offers page now has a week-in-review card, one driver week as one card, stepped Monday 4am to Monday 4am (the owner, Nov 2026, report-only; the reporting work's third round).** `trends.js` (`weekReview`, `weekKeys`, `weekSpanMs`), `journal.html`, `tests/trends.test.js`. At the head of the Trends tab's "How it's changing", not on Today: every figure on it is the tab's own (the ruler, hours online, earned per hour, the marking), which only `/api/trends` holds, and Today asks nothing of that — the card there would fetch the whole range on every open of the page, the Pi's browser included. Hours online and the days they fell on, offers, good offers and good per hour (the tab's ruler), takes (the ✓ or Took bit only, the untrusted counted apart), earned per hour online gross and net (the card pay of the takes over every minute online, net of the rig's own cost per mile, as the grid's), the Money tab's matched-earnings coverage and paid-less-card median for that week, the best and worst slot, and the week's suspect, re-read and unread counts; each line opens the view that explains it (Runs, the list narrowed to the week, the calendar on good or earned per hour, the hour x date chart by weeks, the Money tab, the data-quality fold). Every sum is a pool of the slice table the grid and the timeline use, so a week is the timeline's week row exactly and a run across Monday 4am puts its 3am hour in the week before; the week holding 1 Nov is 169 hours (`weekSpanMs`), which is what earnings.js `rangeSummary` is handed for the week — the function itself, off the earnings and order records the page's own script hands over by event (`money:held`, asked once with `money:ask`; the Trends script shares no state, as `trends:day` already worked), never a second request; with none loaded the line points at the Money tab. *Marked, and only these:* last week's good and earned per hour are set beside this week's only where both weeks have 2 h online on 2 driver days (the calendar's week floor), by compare mode's own tests at its levels (the exact conditional test on k/phi; two widened gamma intervals at 6.85% a side), phi over every week's days; an arrow and colour only where the difference clears, plain words where it does not, nothing under the floor. A weekday x three-hour slot in one week is ONE driver day, so the grid's two-night floor could never be met and is not pretended: a slot is marked by a calendar tile's rule (2 h online, the plain 99% Poisson interval on its good offers clear of the range's good per hour), best the highest marked above, worst the lowest marked below, "none clear" otherwise. Counts are printed beside last week's with no test. A range that starts mid-week says so, and this week says "so far". Nothing new runs on lite: the tab is never drawn there. Checks: tests/trends.test.js 125 → 142 (169, 167 and 168-hour weeks; stepping every Monday across 1 Nov with a week off in it; the 31 Oct run and Monday's 3am hour in the week of 26 Oct, its 4am hour the next; a week by hand at 5 h, 20 good, $4.00/h gross and $2.80/h net; the reference 2.10/h; Monday's slot clear above and Tuesday's 3 h with none clear below; "none clear" at 0.5/h, a 1.5 h slot no candidate; the quality counts; no cost per mile, no net; 4 good in 4 h against 24 marked below with phi 1, the same figure unmarked, a one-night week not compared at all, two weeks without a take not compared into a difference; a part week said; the page's card, its steps and its event seam). On an invented five-week journal (a rig-off Tuesday to Thursday, the 1 Nov change, takes, cards in the car, matched earnings) at 1280 and 390 px, two weeks each, no sideways scroll and no script error. Not yet run on the real journal, so no figure of the owner's is recorded.

**The car's own fix on each card answers what the heat-map entry called unknowable — where the driver was when an offer came — and the places report has a Waited tab for it.** `tools/places_report.js` `waitingLine`, `waitedTable`, the views' `waitedTown` / `waitedGrid` (Trends round, Nov 2026). The entry above, "A heat map of $/hr by area", said the second of pickup-versus-position "is not knowable at all" and so "It still cannot say where to wait". Since the USB receiver every offer row carries the gate's fix, so this groups the cards that came with no taken order in the car by the 2-mile cell the car was in and that cell's town (the NucBox's reverse name for its centre, as the Busy tab), gated fixes only (`MV.fixOf`), ranked by the same `cells()` test (hour-held shuffles, 30 offers on 2 shift days, colour only where the grouping beats chance and the interval clears zero). What that entry's sentence becomes: it can now say where the offers that came while you waited paid more than the same hours elsewhere; it still cannot say where to wait, because offers are dispatched near the car (a place never waited in has no row, so only waited-in places compete), an area may be good for where its trips go rather than its wait, and untimed takes count as waiting. Beside the ranking, per area and block: hours there (inferred: card to next card, capped at 10 min, none across a 30-minute silence — the Busy tab's GPS-log spells are the measured version), offers an hour, the share over target, stays and minutes from a stay's first card to its first good offer. "Where trips leave you" adds the next offer of any kind, its $/hr and whether it cleared the target, and a drop with neither the GPS log nor a placed door is placed by the first card fix within 3 minutes after it (`cardFixAfter`). From a drop to the next Took (`emptyOf`): the two ends' straight line, a lower-bound path through the card fixes between, the minutes, moved (over 1 mi) against stayed, and how dense the card fixes are (`fixDensity`, on the tab). No dropoff is named under 10 trips and no trip's position is written. Checks: tests/placesreport.test.js 402 → 425 (a cell above and one below coloured, a no-effect pair grey, a thin cell listed with its n, cards in the car left out, inferred hours 3.2 and 2.5 by hand, a refused fix no place, the card-fix drop and its 3-minute edge, moved against stayed, fix density's gaps). Not yet run on the real journal, so no figure is recorded.

**No tab said which area paid at a given time: the report's "where" was a score of tabs, each one slice (the owner, a selective driver, Nov 2026), and When & where now opens the Where & when group.** `tools/places_report.js` `whenWhere`, `wwSlotOf`, `poissonCI`, `WHENWHERE_SECTION`, the page's `drawWW`. Pick the driver's weekday (or Weekdays, Weekends, Any day) and one of six blocks, and the areas where the car waited are ranked by good offers per hour waited there. Nothing new finds an area: it reads the Waited tab's `waitingLine` — the cards with no taken order in the car, at the car's own gated fix, by the 2-mile cell or that cell's town, hours credited card to next card (10-minute cap, none across a 30-minute silence) — so never a pin and never DoorDash's map label. The day is the 4am day (1am Saturday is Friday night); the blocks are 4–10am, 10am–2pm, 2–5pm, 5–8pm, 8–11pm, 11pm–4am, round the meal peaks and so a night stays whole in its shift day, chosen, not measured. Good is one dollar cutoff, the top 10/20/30/50% (20 by default) of every counted offer in the range, worked out once, printed ("good = top 20%: ≥ $X/hr") and held fixed across slots, so a poor slot reads poor instead of being graded on its own curve. Each area's rate carries the exact (Garwood) 99% Poisson interval and is marked only where the interval lies wholly above or below the slot's own overall rate; 99% because the driver flicks through up to seventy slots. Ranked at 2 h waited on 2 shift days in the slot, which is the Settled weekday-term entry's one-date cells refused by rule; under it an area is "too little time there yet" with its hours. The slot's own line (hours, offers, good/hr, P90, median) heads the table. Worked out in node and embedded per slot; the page only picks and sorts. The Overview names it in one line and the Method tab says how it is measured and that it feeds nothing: offered, not earned, no verdict, target or accept line reads it, and the line is tuned to no hour or weekday. On an invented 5,257-offer, 44-day record its table is 98 kB of a 483 kB page, with no sideways scroll at 390 px. Checks: tests/placesreport.test.js 425 → 449 (the slot either side of 11pm, midnight and 4am; the interval against chi-square tables and at a count of 2,000; cutoffs over every offer, waiting or not; an area above, one below and one unmarked against the slot's 7.75/hr; Tuesday's best $25 cards not top 20% and all top 30%; a slot's good offers adding across slots; exactly 2.0 h on 2 days ranked, 2.5 h past midnight on one night and 1.83 h on two listed; the table naming only towns and cells the report already holds, with no coordinate or card id). Nine mutations, each killed by name. Not yet run on the real journal, so no figure is recorded.

**A block was the finest When & where could go, so a profitable hour hid inside four that were not (the owner's follow-up, 18 Nov 2026).** The Hours picker now lists the 24 clock hours after the six blocks, under "One hour", in the driver day's order (4am first, 3am last: 3am on a Saturday is Friday's last hour), as one select rather than a fifth control on a bar that already wraps on a phone. Same cutoff, same 99% Poisson marking, same 2 h on 2 shift days floor, so most single-hour areas sit under "too little time there yet", which is the floor working. Under the slot's line an hour strip draws the picked day's 24 hours (two rows of twelve on a phone, one of twenty-four on a laptop): each hour's line for every area together, held to the same floor (grey with its n under it, blank with no waiting) and marked by the same rule against every slot together, so a good hour stands out on a poor day; a press picks that hour. `wwSlotOf` gives the hour, every slot's line carries `ok` and `mk`, `wwHourName` names the hours. **Size, measured on the invented 5,257-offer record:** the table was 98 kB; every hour with every area, 234 kB; kept only for areas that clear the floor in at least one hour of the same day choice (the cut asked for if it more than doubled), 223 kB of a 614 kB page (483 kB before), and the page says how many areas it left out of that hour. It stays over double because what remains are the ranked hour rows, the hour view's own answer. Checks: tests/placesreport.test.js 449 → 461 (3am and 3:59am Saturday in Friday's last hour, 4am Saturday's first; the hours named 4–5am to 3–4am; the strip's Friday hours above, below and unmarked against 5.43/hr where the Friday block was 7.75; Tuesday 7am at exactly 2.0 h with no good offer below every slot, not its own day's 0; Tuesday 8am at 1.8 h grey and unmarked; an area at one hour ranked at 2.0 h and listed at 1.8; the trim leaving out and counting areas that clear no hour, keeping one that clears one; the picker's 24 hours and the Method tab's line). Five mutations, all killed: four by a named check, and one (an hour matched by its block) by the suite throwing on the missing hour line.

**A night across 4am read as nothing on one day and everything on the next: the cards were counted on their own driver day and a whole run's hours on the day it began (the reporting review, Nov 2026, F1).** On a run from 1am to 7am Monday, Sunday's tile said 0 good in 6 h and Monday's 19 good in no time; the calendar's week column put 12 h in the week before and 2 h in Monday's week, beside the week card's 9 and 5 over the same week; "Nov so far · Oct" put the 1 Nov night's 9 real hours into October whole. `trends.js` `onlineHoursBy` sums the slices' own hours (onlinePieces, cut at every clock hour, each on its own driver day) by day, week or month, and every rate takes it: the calendar's tiles, week column and months, the good-per-hour chart and its CSV, one weekday over the weeks. `hoursBy` stays, exported, for the sitting's question, and no rate reads it; the notes that said "credited to the day each began" say "cut at 4am like the cards". Checks: tests/trends.test.js (the 1am-7am Monday night by hand, the calendar's week column, the timeline's week row, the chart and the week card agreeing at 9 h and 5 h, one weekday at 3 h and 19 good, the 1 Nov months at 10 h and 5 h of 15).

**The week card set a week still running against all seven days of the one before, and a week the range cut against the part it held, unsaid (the reporting review, F2, W1-W6, S5).** `weekReview` now gives the counts (hours, offers, takes) to the same weekday and clock time of the week before (`now`, a moment inside this week; `counts.soFar`), the page says "same time last week", "last week (full)" where no such moment is given, and "(only from <day>)" where the week before began before the range; rates are still compared only under the floors. Earned per hour says it is a floor (only a ✓ or Took is a take); the paid line says "in this week"; one row "No slot clearly better or worse" where neither is clear. The best and worst slot is one evening and is said so ("that evening, ... one evening, not a pattern"), marked at 99% shared over the slots that met the floor (Bonferroni): simulated with stats/08_week_null.js (60 no-effect records), weeks naming a slot went 4.6% to 0.7% with no swing; at a 40% night swing 60.5% still name one (78.8% before), because a 40% swing is a real difference between evenings and the slot says only that that evening was. Checks: tests/trends.test.js (Tuesday 7pm against Tuesday 7pm, 3 h, 25 offers, 2 takes; the full week; the cut week said; the slots' 0.5% each; the page's words).

**A night's offers move together, and the quantile intervals drew every offer as its own draw: a 10% night-to-night swing shaded 11% of no-effect median cells, a 20% swing 33% (the reporting review, S1, its most important finding).** Each quantile interval — the grid, the timeline's weeks and months, the month thirds, the calendar's week column, compare mode's two sides — now takes its ranks at the effective n = n / phi_q and scales them back onto the cell's own sorted values (`quantCIw`), phi_q = 1 + (m - 1) rho_q, m the cell's offers a night (sum n² / sum n) and rho_q the record's intra-night correlation of "above the reference", read off Pearson's chi-square over every cell's nights by moments, between 0 and 1 (`qRho`, `qPhiOf`). One pooled phi, good per hour's form, was tried first and left the busy cells under-widened (P75 1.4%, P90 1.7% at a 20% swing; cells hold 13 to 85 offers a night). Simulated with the review's 02_grid_null.js (300 screens a row), no-effect cells shaded before → after: P50 0.77 → 0.64%, 2.86 → 0.57%, 11.3 → 0.52%, 33.2 → 0.40%; P75 0.70 → 0.57%, 2.34 → 0.47%, 9.50 → 0.61%, 30.0 → 0.65%; P90 0.65 → 0.42%, 1.73 → 0.47%, 5.43 → 0.50%, 20.7 → 0.92% at swings of 0, 0.05, 0.1 (cv 0.4) and 0.2 (cv 0.4); compare mode 0.4-0.7% at every swing (13% at 0.1 before); the timeline's weeks 0.3-0.6% and months 0.4-0.7% (11% and 10% at 0.1 before). Power, a +20% Friday and Saturday evening: 92% → 92% shaded with no swing, 84% → 45% at a 0.1 swing, where the 84% stood beside 14% of no-effect cells shaded too; a P90 cell under a 20% swing is grey far more often, which is the honest answer. A calendar tile is one day and stays plain. The table is in trends.js's header, "QUANTILES AND THE NIGHTS". **Earned net is never shaded where a take paid less than its miles cost** (S4, `clamped`): the interval weighs a loss as 0, and drew "above" a cell printing $6.49 against the range's $11.80; its figure is printed grey and the note counts such cells. Every coloured view says "About 1 coloured square in 100 can be chance" (S7). Ties at the ruler's cut count as good, documented and checked, rather than broken by time (S8); the 1 Nov comment on a clock-hour cell's floor corrected. Checks: tests/trends.test.js (the widened interval at phi 1 and 2 by hand, rho_q by hand and capped, 300 no-effect cells under a 20% swing: 0 widened, 21 plain; a net loss never shaded; the tie at $20; the page's line).

**When & where read the hour off the moment shifted back four hours, so on the spring-forward Sunday 5:30am was its 1am and 6:30 and 7:30 both its 3am (the reporting review, F7).** `wwSlotOf` takes the hour from the real clock less four, the day still from the driver-day shift, so its hours are the Trends tab's. **Its interval was plain Garwood, which marked 4.5-12.6% of no-effect areas once the nights swing 40%** (S2, the review's 03_places_plain_poisson.js): it is now widened by phi, trends.js `dispersion` over each area's shift days within each weekday and block, pooled over every area, per town or cell and per top, and the hour strip by one phi over every weekday and hour's days (trends.js `rateShade`'s form; `tools/places_report.js` now requires trends.js, as strategy.js does). Simulated at the marking itself (400 screens of 40 areas a row, 6 good an hour, a 40% swing): plain 4.4, 7.6, 9.4, 9.7, 12.5% → widened 1.0, 1.2, 1.0, 0.9, 0.8% at 2 h on 2 nights, 3 on 2, 6 on 4, 10 on 6 and 20 on 10; at +50% the power is 6-45%. The cards are bucketed once by weekday and hour, not filtered 310 times (R4). The page names its rate "good per hour waited (each gap capped at 10 min, none while carrying)" and says it is not the Trends tab's good per hour online, which counts every minute scanning; the Trends grid's note says the converse (F3/J3). Checks: tests/placesreport.test.js (the spring-forward hours; 60 good in 4 h on swinging nights, plainly above the slot's 9.15 and not marked at phi 7.5; the page's words).

**Section 7 drew its own ruler beside When & where's, counted a Took taken back as taken, and timed the wait to the next good card through the trip taken meanwhile (the reporting review, F4, F5, S6, P1, R3).** The places report works its top 10/20/30/50% cuts out once over its counted offers (`reportRulers`, with each cut's n, over and days) and hands them to strategy.js (`rulers`); section 7 says "the top 20% of this report's N offers over its D days" and When & where says it is the same line — they had put good at $36.60 over 90 offers and $39.60 over 60 on one invented report. `strategyOrders` carries the drop row's `by`, and `acceptedIds` leaves out `by: 'offers'` and `'untick'` (strategy.js `TAKEN_BACK`, earnings.js's), the order's hold still busy; the Gold section's acceptance count reads the same `acceptedIds`, so a Took taken back is no longer an accept there either. The wait counts minutes online and free (the runs less the holds); the reviewer's case, let go at 7pm, a trip taken 7:02 to 7:40, the next free good card at 7:41, is 3 minutes, not 41; the open waits are said beside each median. The heading is "Good offers not taken on the record", with "no answer" its own count ahead of "let go". The page's data no longer carries the list of every wait, which nothing read. **The Waited tab called a card at its own target a "good" one** (F8): its columns say "first card at target" and "stays with a card at target", and the comment that called that the Trends tab's word is corrected. Checks: tests/strategy.test.js 132 → 137 (taken back on the page and on the panel, a ✓ standing; 3 free minutes and the open wait; a ruler handed in), tests/placesreport.test.js (one ruler both ways, the heading and the counts, `by` carried, the page's data, the Waited columns).

**Paid against the card compared Uber's pay with the card as read at the Took, after the fold had re-read it ($1.68 "Boost+" that was $9.50: $7.82 more and a match to check) (the reporting review, F6).** earnings.js `ordersFrom` gives a record's candidate `cardPay`, the folded offer's `corrected.to`, and a match carries it (`cardPayOf`, also server.js's pick); the match is still scored on the Took-time read, so the same trips match at the same scores. Checks: tests/earnings.test.js 267 → 270 (the corrected figure carried, every match and score unchanged; the week rows' median blank under three trips and a cut week said "part", S8, `WEEK_MEDIAN_MIN`).

**A 3:30am trip on the night the clocks go forward came out 4:30, and a week from before the order records read every Took as matched (the codebase review, Dec 2026).** earnings.js `startMs` put a small-hours trip on the day after its heading by adding 86,400,000 ms to the heading's day; the spring-forward night is 23 hours and the fall-back night 25, so under TZ=America/New_York 03:30 on 7 Mar 2026's heading read 04:30 EDT, and 02:30 and 03:30 on 31 Oct's read 01:30 and 02:30 EST. A Took at 03:20 against a 04:30 start is past `START_GATE_LATE`, so the trip went "no order on file"; `endMs` and `momentOf` carried the hour. It now builds the time on the next calendar day (Date carries a month's end). And `rangeSummary` counted the orders taken from order records only, adding a run rebuilt from took/drop rows only when a trip matched it, so a pre-record week of 20 Tooks with 5 matched said 5 of 5 and `COVER_THIN` could never fire. It takes an optional `opts.runs` (/api/journal's takenRuns) and counts each one in range that no record of its offer covers within `RECORD_MATCH_MS`, paired when a rebuilt match names it; without it the answer is as before (journal.html hands the runs in under the earnings-review work). Checks: tests/earnings.test.js 286 → 291 (01:30, 02:30 and 03:30 on both 2026 change nights against the next calendar day, 03:30 still 03:30 with Uber's finish after it, an ordinary night, an evening and 30 Nov's 00:45 on 1 Dec unchanged; 20 rebuilt Tooks with 5 matched are 5 of 20 and thin, 5 of 5 without the runs; a run a record covers, one out of range and one handed in twice counted once); the four but the unchanged-night check fail on the code before.

**The Trends tab redrew all twenty-odd views for a ruler press, By week or a resize, and the places report read at most 20,000 offers, the newest, saying so only on stdout (the reporting review's performance round, T1-T9, R1-R4).** Measured with the review's own scripts (gen.js's invented journals at 1x, 11,721 offers, and 3x, 35,508; a 412 px phone at 4x CPU throttle; before at 1a1cb69). *Trends:* a press redraws what reads it (`PARTS`), "When to drive" first and the rest after a paint; periods once per answer and grouping; the range's $/hr sorted once into a Float64Array for the ruler and every reference; period sums in one pass; `unpack` works the clock once per day and hour; widths read before any write and scroll positions after; the folded shape of offers, with the rate card's 200-draw bootstraps, drawn only when opened (at its real width, which a closed fold lacked); the CSVs built on their own link's click; no title on a day timeline's thin square; /api/trends gzipped at level 1 (1.32 MB → 455 kB at 3x). 1x before → after: All pressed to the tab drawn 4.3 → 3.3 s (fetch and the offers list included), a figure switch 0.38-0.50 → 0.28-0.32 s, a ruler press 0.89 → 0.48 s, By week 0.87 → 0.15 s; 3x: 6.4 → 4.6 s, 1.06-1.23 → 0.75-0.81 s, 2.27 → 0.96 s, 1.87 → 0.40 s. The same figures: 63 views compared old against new on the 1x record, none differ. *The places report* pages back with /api/journal's new `until` (only the offers listed stop before it; the window's figures are unchanged) until nothing is cut, and a server that cannot page leaves a line at the head of the page (R2); the median bootstrap sorts a typed array in place, the same interval for the same seed, checked against the old path (R1). Its run, 1x: 67.2 → 36.7 s; 3x, over the same newest 20,000 offers (the old cap): 129.0 → 73.5 s, and the whole 36,057 now read, 152.5 s. Checks: tests/trends.test.js 142 → 163 (with the rounds above: gzip, `until`, the unpack clock across both changes, the page's plan), tests/placesreport.test.js 464 → 476.

**Nothing could say what the reports read on the owner's own journal without handing back the journal (the reporting review).** `tools/report_check.js`, run on the NucBox like the places report (its loadJournal, paging, and /api/trends), prints aggregates only: what was read and whether it was cut, the GPS fix coverage, the top 10/20/30/50% cutoffs as Trends and the report each work them out, every Trends view's cells at the floor and coloured per figure, hours online by the one rule beside the sittings', the takes by each view's rule (Trends' ✓, the Money tab's standing Tooks, section 7's Took or ✓) and the weeks they disagree, each cost per mile on the rows with its dates, the shares re-read, suspect and unread (re-offered and raised are not marked on the record, and it says so), and how long the main computations took. Never a place, coordinate, text, id or one trip's amount. README's NucBox section says how to run it. Checks: tests/reportcheck.test.js (new, 14: an invented journal worked by hand, a Took taken back in no rule, every id, text, place, coordinate and pay looked for in the output and none found, a cut read said). Not yet run on the real journal.

**No CSV the offers page made carried the car's position, and none of them opened cleanly in Excel (the owner, Nov 2026: "the CSV download does not seem to include the GPS data — could the CSV output be improved so the dates and times are also Excel friendly for making charts?").** The Offers tab now has "⤓ Every offer (CSV)" under the list: `trends.js` `offersCsv`, made in the owner's browser on the press from the `/api/journal` offers of the range pressed (asked again with `limit=0` where the page's own copy was capped), trends.js fetched only then, and nothing sent anywhere new. One row per offer id, the newest copy (`distinct`, the fold's rule), oldest first: `datetime` local 'YYYY-MM-DD HH:MM:SS', `date`, `time`, `weekday`, `hour` 0–23, `driver_day` (the 4am day, `dayKeyOf`), `driver_weekday`, `week_start` (its Monday); app, pay, boost, card minutes and miles, $/hr, $/mi as plain numbers; `panel_said` (the row's own state), `driver_marked` (taken for a ✓, passed for a Passed, empty for silence — Settled), `during_job` (Advice.busy or a pairing the rig recorded); `good_top20_of_range`, the Trends tab's own `ruler` at 20% over the same offers, its cut printed beside the link; counted, suspect, doubt, pay re-read, pay unread; `lat`, `lon` (six places), `gps_ok`, `gps_err_m`, `gps_age_s` wherever the row carries a coordinate (a refused fix is written with gps_ok "no"), empty where it carries none; pickup, dropoff, offer id. **keepPlaces:** a row written under it off keeps no position (journal.py `fix_fields`), and while the server reports the rig's setting off (`/api/journal`'s new `keepPlaces`, null where no scanner has said, as at home) the GPS and place columns are empty on every row, as `recordPlaces` empties a record kept with places off; the columns stay, and the line says so before the press. Lite hides the link (it never loads trends.js). `/api/trends` is unchanged and still carries no position. The other CSVs: every one now goes out with a byte-order mark (Excel otherwise opens UTF-8 in the local code page); a missing value is an empty cell, never null or NaN; text that opens with = + - @ (a misread icon row, "+ 1 order", a pickup written as =HYPERLINK) gets an apostrophe, a plain number such as -3.50 keeping its sign (`safeCell`, copied into the order records' `csvCell`); the Trends daily and weekly tables append `week_start` and the daily its `weekday`, the hourly table appends `hour_label` beside its integer `hour`; the order records keep every column where it was (tools/shift_report.py and its suite mirror them). Checks: tests/trends.test.js 142 → 165 ('[offers csv] 3:59am Friday: ... Thursday's driver day and week', 'the clocks go back (1 Nov): both 1:30ams ... belong to Saturday's driver day', 'good_top20_of_range is trends.js's ruler over the same range', '...empty, never null or NaN, on a row with no fix', 'keepPlaces off: the GPS and place columns stay, and are empty', 'a formula is defused with an apostrophe', '...the fix reaches the offers page by /api/journal alone'); rpi/test_offerspage.py ('[every offer csv] nothing is made before the press', '...a file with a byte-order mark', 'a range whose list was capped asks again with no cap', '[order record csv] ...with a byte-order mark in front').

**Where the car was when offers came up was a table of areas and nowhere a picture, and going online at home could have drawn the house (the owner, Nov 2026: "I am also very curious what the relationship between my GPS location and the offers observed looks like").** `tools/places_report.js` `aroundYou`, `homeOf`, `gridCell`, `AROUND_SECTION`, the page's `drawAround`: an "Offers around you" tab after When & where. The Waited tab's line (no order in the car, the car's own gated fix; never a pin, never DoorDash's map label), one dot per offer, coloured by its own $/hr against When & where's fixed cutoff for the top 10/20/30/50% picked (20 by default), with that tab's Day and Hours choices (blocks and single hours), on the Map tab's Leaflet and tiles, or on a blank square with a mile to scale when there is no internet. Dots rather than a coloured grid because a dot is one offer's fact and nothing estimated is coloured: the heat-map entry's fault was a band edge read off a dozen offers. Each dot keeps only its quarter-mile square and is spread on a sunflower inside it, and a square is drawn only where the car was on two shift days, so a door after a drop is never a dot. **Home, chosen and said on the page:** each driver day's starting stay (every card before the fix first lies over 0.3 mi from that day's first fix) and every card within 0.3 mi of a first fix two or more days share, on any day; 0.3 mi is the report's PLACE_APPROX_MI, about six times the GPS gate's worst error. The cost, also said: a day begun at a restaurant loses that first stay. Beside the map, three charts that need none: the share good by whole-mile ring from the centre of the 2-mile cell with the most credited hours among the dots drawn (Wilson 95%, figures at 10 offers); When & where's own slot table drawn as bars with its 99% whiskers and marks; and the share good with the median $/hr by the card's own drive to the pickup (`toPickupMiles`, which offer-parser.js splits off where the card prints "x min (y mi) away", mostly Uber's), every counted offer, no GPS. Descriptive: no distance or $/mi rule, no floor, and nothing reaches the rig. The page computes this tab's counts by ring and band itself (said in its script), since every slot of them precomputed would be most of the file. Checks: tests/placesreport.test.js 463 → 484 ('[around] home: each day's starting stay is left out until the car first moves over 0.3 mi', '...a usual start ... is left out on any day', 'going online at home never draws home: no square within a mile of it', 'banding: When & where's fixed cutoff', '[around browser] offline: 135 dots on a blank square, 45 coloured good', '[privacy] the tab's data hold no id, time, text, door, pickup or dropoff of a card').

**The Trends tab answered "when" in twenty views and "where" in none, and a holiday or an order offered three times over set the scale of every chart (the owner, Nov 2026: "a simplified overview that lets you expand into more specific details ... when (time of day, day of the week, etc) and where (gps, pickup and drop off areas)"; "many very high paying orders to fast food places tend to be undeliverable and the price ends up being very high but is not real ... or certain days like Halloween pay very well").** The reporting work's round B. *The Overview* (journal.html `drawOverview`): one line — "Good = top 20% of this range: ≥ $Y/hr · $/hr is after $0.30/mi (card miles)", dated where the rows' own cost per mile changed in the range (`/api/trends`' new `costs`, trends.js `costNote`) — and the tab's one "Descriptive only — never moves your line" (the dozen repeats gone from the notes); **When**, the best three and weakest two windows (trends.js `findWindows`: 1 to 6 whole clock hours in a row, in the driver day's order, on one weekday, Weekdays or Weekends; good offers per hour online, the grid's own figure; the grid's floor, 2 h online on 2 days; every hour inside a window tried; clear where the grid's widened Poisson interval leaves out the range's rate, the 99% shared over every window searched, Bonferroni, as the week card shares it over its slots; the most clearly different taken first and none sharing an hour, then listed by good per hour; each with the wait for a good offer, earned per hour on the ✓ offers before costs, and how much data, "on 4 Fridays, 12.3 h online"), "No window clearly better yet" with the three highest as "leading, not yet clear" otherwise, and untried hours listed apart, never as weak; a window pressed opens Every chart on the grid in good per hour with its cells marked and the cell panel on the window whole (`cellDetail` takes lists of weekdays and hours); **Where**, the pickup and drop-off towns printed on the cards (`towns`, map-view.js `townOf` over advice.js `area`, the Targets lines' rule) off the offers the list already holds, handed over by an `offers:held` event, so `/api/trends` still carries no place, ranked by share good from 30 offers on 2 days, "clearly" at 99% shared over the towns, and the places report's When & where and Offers around you linked by `/api/placeslink`; **This week**, the week card; and the offers past the bulk's edge, listed. *phi at each window's length, measured, not borrowed:* with the grid's per-cell phi a four-hour window was clear by chance in 9.3% of no-effect records with a 40% night-to-night swing, because a slow night lowers every hour of it; measured over every single weekday's windows of that length, each night's good and hours summed, it is 0.3–1.3%. Simulated (300 invented records of nine weeks, ~4 evenings a week, 9 hours a night, 4 good an hour; sim in the session's scratchpad):

| record | any window clear by chance | a real Friday 6–10pm found |
|---|---|---|
| no effect, no night swing | 0.7% | — |
| no effect, 20% swing | 0.3% | — |
| no effect, 40% swing | 1.3% | — |
| Friday 6–10pm +50%, no swing | — | 34% |
| Friday 6–10pm +50%, 40% swing | — | 10% |
| Friday 6–10pm +30%, 13 weeks, 40% swing | — | 3% |

The last two rows are the honest cost: on a record whose nights swing like the owner's, "No window clearly better yet" is the usual answer for months, and the leading three are what there is. *Re-offered cards* (server.js `markReoffered`, in the fold, so the offers page, the every-offer CSV and `/api/trends`' flag bit `F_REOFFER` read one definition): the record never marked them (report_check said so) and DoorDash's "raise" in the shared reader is the crop box raised over a stacked card, not a pay rise; marked are an id whose readings span more than 3 min (journal.py `_returning` files a card identical to the cent under its first id) and two ids of the same trip — the same app, pickup and dropoff as printed, or pickup, card minutes and miles where neither names a dropoff — inside 30 min, both of them; set only where true. *Special days* (trends.js `specialDays`, `specialDayOf`): New Year's Day and Eve, Valentine's, Super Bowl Sunday (the 2nd Sunday of February from 2022 — 22 weeks after the first Sunday after Labor Day, the same day by construction: 13 Feb 2022 to 8 Feb 2026 as played, 14 Feb 2027, 13 Feb 2028; the 1st Sunday before), Mother's Day (2nd Sunday of May), July 4th, Halloween, Thanksgiving (4th Thursday of November), Christmas Eve and Day, each a driver day; and the owner's own, kept by `/api/specialdays` in `special-days.json` beside the journal (dates only, at most 400; `{add}` or `{remove}` and nothing else, a real date from 2020 to 2099, written to a part name and renamed; lite shuts it), starred on the calendar and marked there. *The switches* (`leaveOut`): Leave out re-offered/raised cards and Leave out special days, off by default, reading only — a special day's offers and its minutes online leave together (runs cut at 4am), a re-offered card's minutes stay — saying how many offers and which days they take out and how the good line moves; the CSV gains `special_day` and `reoffered`, appended, and loses no row. *Outliers* (`axisCap`): a chart of single offers stops at the higher of P99 and the upper quartile plus three middle halves, with "↑ N above $X/hr" on its edge, pressed for the list (time, app, pay, minutes, miles, $/hr; no place) — a drawing's edge, not a floor or a cap on pay: every offer stays in every figure. *Labels*: an offer's $/hr says after its cost per mile on the card's miles; earned says before costs (Gross) or after the rig's cost (Net); pay and money figures say before costs. *The UX review's cleanup:* D1/D2 Each day (now with its top tenth), good per hour by day, the pay spread and the app share folded with By day / By week beside them (C1); D3 Weekdays vs weekends gone from Compare; D4 the timeline folded, opening on Weeks, Months hidden under three months with data; D5 days of the month hidden under three months; D6 one weekday's button hidden under four of that weekday, This month vs last under two whole calendar months (`reveals`); C2 the ruler chips say they set good on every chart; C3 the hour chart's line is "panel target (not Good)"; J1 Typical, Top quarter, Top tenth and offers in the labels; N1 one sentence under each chart and the method in one "How this is measured"; L1 the last line points to When & where; L2 one day, not one days, where touched. *Speed* (the review's pw.js, gen.js's invented journals, a 412 px phone at 4x CPU throttle, before at 8f6c28e): All pressed to the tab drawn, fetch and offers list included, 1x 3.65 → 2.97 s; 3x 5.29 → 4.10 s; the tab's DOM after the first draw 2,516 → 292 elements at 1x (5,852 → 292 at 3x); a ruler press 0.36 → 0.13 s (3x 0.92 → 0.26); Good/hr 0.34 → 0.15 s (3x 0.88 → 0.41); By week 0.13 → 0.02 s (3x 0.40 → 0.03); the folded charts are paid for when Every chart is opened: 0.43 s at 1x, 0.62 s at 3x (press to two frames after its toggle). Checks: tests/trends.test.js 186 → 221 ('[special] Thanksgiving is the 4th Thursday of November: 26 Nov 2026, 25 Nov 2027, 23 Nov 2028', '[special] Super Bowl Sunday is the 2nd Sunday of February from 2022 ...', '[leave out] off: the same rows and runs by identity; special days ...', '[windows] a Friday evening at 2.5 times the rate is found whole ...', '[windows] with no effect: "no window clearly better" ...', '[windows] untried hours ... never ranked as weak', '[windows] one night, however strong, is under the floor', '[outliers] three wild offers over 200 of the bulk ...', '[costs] a change in the range ...', '[reveals] ...', '[reoffered] the same trip twice in 30 min (both marked) ...', '[special days] a real date is kept; Feb 30, an extra key, two at once, an array, 2019 and a dressed-up date refused', '[special days] a lite rig refuses them in lite\'s own words ...', '[wording] the Overview\'s When, Where and switches say what paid, never take, decline or accept', '[labels] ...', '[round B] D4 ...', '[round B] D5/D6 ...'); rpi/test_lite.py 1243 → 1247 (the door shut, GET and POST); rpi/test_lint.py 442 → 444 (`rpi/special-days.json` and its part file ignored).

**A phone on a lite rig's Wi-Fi never got the offline shell (found by the pages fix round).** sw.js installs the shell with one Cache.addAll, which fails whole on a single 404, and lite/lite.js shuts map.html and shift.html, both in ASSETS — so on a lite rig the worker's install failed every time and every refresh after it. **Fixed:** /api/lite's answer carries `shut`, the shell pages lite refuses (lite.js `SHUT_PAGES`), and sw.js `shellList()` leaves those out of the install and the refresh; a full rig answers lite: false and an unreachable or older server gets the whole list, as before. SHELL v56. Checks: rpi/test_lite.py +27 (the shut list names ASSETS entries, each refused 404 on a lite server, every other ASSETS entry served; sw.js reads the list).

**Compare's B vs A grid could never shade a cell on its default periods (report_check on the owner's record).** The periods it opened on were the last seven driver days against the seven before, and the grid's floor is two days a cell: a week holds each weekday once, so every one of the 168 cells failed it, on every record. **Fixed:** journal.html drawCompare opens on the last 28 driver days against the 28 before (four of each weekday a side), and when no cell meets the floor the note says why — a period under two weeks holds each weekday once — and points to the hour chart, which pools the weekdays; report_check tallies the same periods (`compareLast4Weeks`). A week against a week stays the week card's. The hour × date timeline's day rows can never shade either, and say so already (a single day-hour stays grey; the weeks and months are what can be shaded).

**The first run of report_check on the owner's copy at home could not say why so many cards were marked re-offered, nor that the copy had stopped growing (Nov 2026).** It ran clean otherwise: the cutoffs one figure in Trends and the places report at every top, hours online equal by the slices and the sittings. Two things it could not answer. The re-offered share was higher than undeliverable orders coming round should give, and the suspicion is the pair half of `markReoffered`: where a dropoff is printed as a town, two different orders from one busy restaurant to one town inside 30 min share a key. And the copy's newest offer was weeks old, which reads the same as a stopped sync or no driving — it was neither: report_check and places_report.js defaulted to 8081, the NucBox's relay server with a journal of its own, while the rig syncs to 8082 and places_nightly.sh already read 8082. Both now default to 8082, README's examples too. **Done:** report_check's `reofferedHow` re-finds the pairs with the server's key and window (a check reads server.js's REOFFER_WINDOW_MS) and prints how many marked cards are in a pair and how many by an id coming back alone, the pairs keyed on a printed dropoff against pickup + minutes + miles, how many agree on card miles (±0.2) and minutes (±2) — the same order offered again keeps its route, two orders seldom agree on both — how the pay moved, and the median gap; and a `newest:` line when the newest offer is three or more days old. Counts only. The owner's breakdown came back: every mark from the pair half, the median pair 27 s apart, half the pairs the same pay and two thirds the same route — one card filed under two ids while still up, not an order coming round. So `markReoffered`'s pair half now needs the second card first seen more than REOFFER_GAP_MS (60 s) after the first was last seen, and report_check counts the pairs either side of it. Open: those one-card pairs are still two offers in every count (journal.py files them apart; why needs the rows, and the fix belongs to the shared reader, both ports). tools/twin_ids.py (20 Nov 2026) reads the journal and says, in counts and differences only, which of _returning's tests the second id failed — the payout (a lost decimal point, 25 cents or less, more), the minutes, the miles, no miles, the places, or none (something before _returning chose) — and whether a later reading of the second id came back to the first's figures; tools/test_twin_ids.py holds it to invented rows and to printing no place, payout, id, app or time. Checks: tests/trends.test.js's fold check +1 fixture (one card under two ids 25 s apart, not marked); tests/reportcheck.test.js 14 → 21 (the gap the server's; one re-offer, two orders to one town and one id back alone, worked by hand; the newest line; no place, id or pay in the breakdown; the window the server's).

**The places report opened on the best line to hold out for, and nowhere said when or where (round B, the same request).** `tools/places_report.js` `glanceOf`, `glanceSection`: the Overview now opens on When — the best windows by good offers per hour WAITED (trends.js `findWindows` over When & where's own line and 20% cut, When & where's floor, so the offers page and the report find windows by one rule and differ only in the hours they divide by, which the page says) — with the waiting areas by the car's own fix inside each window, home left out by `homeOf` (each day's starting stay and anything within 0.3 mi of a usual start; a new view, so no existing table moves: When & where, Waited and Busy still count home, as Settled's The reports keeps them), and Where — the pickup and drop-off towns printed on the cards (`towns`), each part linking to its tab, "Read before the numbers" a link at the top. Kept in the embedded data as `pick` and `drop`, so the report still holds no field named after a card's end. When & where's hour strip greys an hour with no time waited, and on a phone its P90 and Uber · DD columns become a line under the area's name (R1). Checks: tests/placesreport.test.js 496 → 500 ('[glance] the windows are trends.js findWindows over When & where\'s line ...', '[glance] two hours a Friday evening in A, begun at home: A is the window\'s waiting area, home\'s cards left out', '[glance] the waiting areas in a window leave home out ..., a new view: When & where\'s own slot table still holds home\'s cell', '[glance] the Overview opens on When and Where ...').

**A thousand sorts a median: the report's bootstrap still sorted every resample after R1, 37% of the run on the invented 11,721-offer journal (the reporting code's second review).** `tools/places_report.js` `bootCI` sorts the values once and, per resample, counts the draws that land on each rank and walks the counts to the middle rank (or two); a quantile's statistic (`qOf`, which now says its q) takes the same walk to its two straddling ranks. The draws are the same `values[floor(r() * n)]` in the same order and the arithmetic is the sorted paths' own, so the intervals are the same to the bit: 780 intervals (13 sizes from 2 to 3,000, ties on a third of them, the median and q = 0.25, 0.5, 0.75, 0.9) old against new, none differ; the report built on the invented journal at 9247f36 and after, every one of the 43 CSVs byte for byte and the page with its embedded data identical but for the "made" stamp. One `bootCI` at n = 3,000: 269 → 27 ms (median), 59 → 29 ms (P90). The whole report, two runs each: 37.4 and 37.9 s → 22.8 and 23.2 s. Checks: tests/placesreport.test.js 500 → 502 (the quantile walk against its statistic called on every resample; the median's interval read off 200 values in fewer than 20,000 reads, where a sort a resample read them 200,000 times, and still `bootCIPlain`'s).

**"Gone quiet" flagged every busy town, because its Poisson sum started at exp(-lam), which is 0 over lam of about 745 (the reporting code's second review).** `poissonLE` multiplied up from `Math.exp(-lam)`, so every term was 0 and a town expecting 1,141.96 offers in its last 14 shift days that got 1,138 read p = 0 (true 0.461). It now sums in logs, as When & where's interval already did. On the invented journal, quiet_towns.csv before → after: Mockville 0 → 0.461 and no longer flagged; Faketown 0 → 0.048 and Inventon 0 → 0.012, still flagged (1,092 of 1,148 and 1,070 of 1,146 expected); Nowhere Falls 1,086 of 1,203, p under 0.0005 either way; the places' table unchanged (their counts are tens). Checks: tests/placesreport.test.js 502 → 504 (P(X ≤ 2; 3), P(X ≤ 800; 800) and P(X ≤ 1,138; 1,141.96) against an lgamma sum worked separately; a town sending 60 a day for 41 days not gone quiet).

**When & where's widened interval rounded its effective count down: 6.67 good drew the interval of 6 (the reporting code's second review).** `wideCI` hands `poissonCI` k / phi, rarely whole, and the report's own Garwood sum ran over whole terms to floor(k), so 6.67 at 99% gave 1.54-15.66 where the exact interval is 1.87-16.65: both ends low, the marks leaning to "below". `poissonCI(k, conf)` keeps its signature and is now trends.js `poisCI(k, 1 - conf)`, the one copy, by its regularised gamma over a real k. On the invented journal only `whenwhere` in the page's data moved (CSVs identical): 705 lower and 712 upper bounds of 21,900 leaves, and one "below" mark gone (16 → 15; "above" 3 → 3). Checks: tests/placesreport.test.js 504 → 505 (6, 6.67 and 7 at 99%: 6.67 between them, at `poisCI`'s figures).

**Past about 125,000 offers the report, report_check and the every-offer CSV would each have thrown "Maximum call stack size exceeded" (the reporting code's second review).** `Math.min.apply` and `Math.max.apply` pass the whole list as arguments, on the stack, and they were taken over every offer's time: the report's span, Gone quiet's newest offer and each town's last, the --gps window, the Offers around you tab's blank-square bounds (an Any-day slot holds a dot an offer), `tools/report_check.js`'s first, last and newest, and journal.html's every-offer file name. Each is a loop now (`minOf`, `maxOf` in `tools/places_report.js`, which report_check reads; the two pages inline); the short lists (a curve's points, an area's groups) keep the one-liners. The report on the invented journal: CSVs and page data identical, the page's script differs by the loop only. Checks: tests/placesreport.test.js 505 → 507 (Gone quiet over 130,000 offers, which threw before; `minOf`/`maxOf` over 200,000, none and a NaN), tests/reportcheck.test.js 21 → 22, tests/trends.test.js 221 → 222 (no spread over every offer left in either).

**The Trends daily CSV could count "good" by each row's old target under a header naming the ruler, and trends.js carried three functions nothing called (the reporting code's second review).** `goodOf` fell back to round one's per-row flag (over its own target at the time) when no cut was given, and `csvPeriods` fell back to that count when no goods were given: the file's `good` column would then contradict its `good_from_per_hour`. The page always passes both (journal.html's `csvs`), so the fallback was a trap for the next caller, not a live fault. `goodPerHour` and `compare` count only at the cut (none without one), and the CSV's `good` is the goods' count or empty; `periods` no longer counts the flag, which nothing read. Removed, with no caller in the repository: `withClock`, `shadeOf` (its checks now ask `shadeQ` at the median, the call every view makes) and `hoursByCell` (its check removed; `onlinePieces`, which it summed, keeps its own). `hoursBy` stays: report_check reads it. Checks: tests/trends.test.js 222 → 223 ($20, $22 and $30 under a $25 target: 3 good at a $19 ruler in the CSV, empty with no goods, 0 with no ruler in good per hour and in two periods, which read 1 before).

**"Top 10%" in the places report's Best tab was of each three-hour block and everywhere else of the whole range, under one header (the reporting code's second review).** The Best tab's tiers (`tiersOf`) hold a late-night offer to late-night offers; When & where's ruler, the Strategy tab and the Overview's spread take the top 10% of every offer in the range. Every column and page header that counts the tiers now says "(for its hours)": the Best tab's good-offers, waiting and size tables, the top-share tests, and the Places and Restaurants tables, whose note already said "in their own three hours". Labels only: the CSVs (named by key) are identical on the invented journal, and the page's data differs by the column labels. Checks: tests/placesreport.test.js 507 → 508 (each of the Best tab's ten tier columns, and no bare "top 10%" header on the page).

**Six copies of one quantile, four 4am day keys, two taken-back lists and three floors each written twice were in the reports, all agreeing only by care (the reporting code's second review).** advice.js now exports the one R type-7 `quantile` (a sorted list), `median` ((a + b) / 2), `dayKeyOf` and `weekKeyOf`; trends.js (`q`, `dayKeyOf`, `weekKeyOf`), `tools/strategy.js` (`quantile`, `outingOf`), earnings.js (`q7`, its inline median, `driverDayOf`, `weekOfDay`), the places report (`quantile`, which sorts then asks it, `outingOf`, every `MV.median`) and journal.html's `percentile` read them, under their old names where those are exported. earnings.js read its own `DAY_STARTS_AT = 4` and now takes advice.js as trends.js does: required beside it in node, `root.Advice` in the browser, where journal.html loads advice.js in its head and adds earnings.js only when the Money tab asks. `TAKEN_BACK` is earnings.js's, exported; strategy.js reads it. The 10 (trends.js `DAY_MIN`, the report's `DROP_MIN_N` and so `DESC_MIN_N`, strategy.js's `DIST_MIN_N`) and the 30 (trends.js `FLOOR`, the report's `MIN_N`) are trends.js's. Kept apart on purpose: strategy.js's median is the quantile at a half, a + (b - a) / 2, which can differ from (a + b) / 2 in the last bit and so by a cent after rounding; the bootstrap's in-place `qOf`; map-view.js's median and server.js's `percentileOf`; and the groupBy variants, Wilson against Clopper–Pearson, the two quantile-interval methods, the r2 variants, placeKey's two meanings, `wwSlotOf`, `isoWeek` and journal.html's `dayOf`. The one change in behaviour: a day key of a stamp no clock reads is null in trends.js and earnings.js too, where they made "NaN-NaN-NaN" (no row reaches them without a time). The report on the invented journal: every CSV and the page identical but for the "made" stamp. Checks: tests/placesreport.test.js 508 → 514 (each consumer's function is advice.js's own, by identity; the keys' 4am cut and Monday; the quantile and median by hand; one source for the 4, the 10, the 30 and the taken-back list; no file interpolating its own sorted quantile or writing its own 4 or floor; earnings.js taking Advice, after advice.js on the offers page).

**One file of 6,600 lines held the whole places report, its page's ~890-line script inside String(function) where no linter read it (the reporting review, round 2).** `tools/places_report.js` is cut along the sections it already had: `tools/report/stats.js` (the floors, the small pieces, the bootstrap, the grid, and the words a verdict prints with), `tools/report/place.js` (placing a pickup by the rig's rules, the NucBox chain), `tools/report/tables.js` (the ranking, coverage, the second and third passes, the Strategy tab's orders), `tools/report/whenwhere.js` (trips, waits, When & where, Offers around you, the glance), `tools/report/render.js` (the verdicts, the Targets tab's area lines, the page), `tools/report/csv.js`, `tools/report/io.js` (the server, the NucBox, the GPS log, parseArgs and main), and the page's style and script as real files, `tools/report/page.css` and `tools/report/page.js`, read once when render.js loads. Nothing reworded or re-decided. The modules read each other by name in one direction (stats, place, tables, whenwhere, render, csv, io) and none writes another's names; io.js asks for `analyse` when `main` runs, since places_report.js, which requires it, keeps `analyse` and re-exports all 166 names it exported, in their order, so the suite, `tools/report_check.js`, `tools/strategy.js` and `tools/places_nightly.sh` read it as before. page.css keeps its comments for its reader and render.js leaves them out of the page; page.js is read from the line that opens its function, its header left out. The GPS log's two helpers name tools/ for shift_report.py, which `__dirname` no longer is. Proof: the report built on the invented 11,721-offer journal at 924be14 and after, each of the 43 CSVs byte for byte and `index.html` identical but for its two "made" stamps; `--help` the same bytes; every re-exported value the same, and every function's source but those two helpers'; page.js, linted with the browser's globals, reads no name it does not define. ES5 and the async functions it had, nothing newer, so the NucBox's Node 18 runs it. Checks: tests/placesreport.test.js 514 → 515 (its one-copy check reads the cut files too, or it would ask the one that keeps only analyse); tools/test_shift_report.py's "nothing reads it" counts tools/report/ as the report's own.

**Leaflet on the places report's page came from unpkg with no integrity, while map-view.js's needLeaflet pinned both files by digest (the reporting review, round 2).** The page holds the record's places and figures, and a CDN serving anything else ran its script in it. The `<link>` and `<script>` now carry `integrity` and `crossorigin="anonymous"` (a browser checks an integrity only on a CORS fetch; unpkg answers with Allow-Origin *), and the digests are map-view.js's own: `LEAFLET_SRI` is exported and `tools/report/render.js` reads it, so the version and its digests change in one place, and a URL it pins no digest for stops the build rather than going out bare. On the invented journal the page differs by those two tags and nothing else; the CSVs are identical. Checks: tests/placesreport.test.js 515 → 517 (both tags carry map-view.js's digests as CORS fetches; the digests are sha256 and not empty). Mutation: the script's tag written bare fails the first.

**A plain `.leaflet-container` rule on the offers page coloured nothing, the fault map.html's `#map.leaflet-container` fixed in 3e7db76 (the review of the pages, round 2).** leaflet.css arrives after journal.html's sheet (MV.needLeaflet adds it when the sheet's map is first wanted), and its own `.leaflet-container { background: #ddd }` won the tie on order. The map's ground was `#sheetMap`'s own rule all along, whose id outranks Leaflet's class wherever it loads, so the plain rule is gone rather than given the id and said twice; the comment on `#sheetMap` says why the id holds it. Checks: rpi/test_lint.py +1 (no page that loads Leaflet after its own sheet, journal.html, map.html or live.html, styles a bare `.leaflet-container`). Mutation: journal.html as it was fails it.

**Two more copies of advice.js's median were left after the one-copy round: the offers page's `medianOf` (its card-against-what-it-took table) and `tools/measure_places.js`'s `median` (the reporting review, round 2).** Each was advice.js's `median` line for line: the same numeric sort of a copy, the same middle index, (a + b) / 2 of the two middle values, null for none (`medianOf` sorted before asking for none, which answers the same). Both are `Advice.median` / `A.median` now, read under their old names. map-view.js's median and strategy.js's quantile at a half stay apart, for the reasons the one-copy entry gives. Checks: tests/placesreport.test.js 517 → 518 (both files read advice.js's median and define none of their own); tests/measure.test.js 64 and rpi/test_offerspage.py unchanged.

**Round one's per-row "good" flag was still packed by trends.js into every /api/trends row, and nothing read it (the reporting review, round 2).** `F_GOOD` (over the row's own target at the time) went into the flags and came back out of `unpack` as `good`; since the ruler took over, every count of good is `isGood` against the cut, and server.js, journal.html, `tools/report_check.js` and the places report read no row's `good` — only aggregates of that name, counted at the cut. The flag, its unpacked field and the `target` it was worked from are gone. Bit 2 is left unused rather than the bits above it moved down, so an answer packed before reads the same (`F_TAKEN` is still 128, `F_REOFFER` 256). Checks: tests/trends.test.js, 223 still: its "good is the row's own target" check is now that no row carries `good`, the packed flags never set bit 2, and a row packed with it reads ok, suspect, taken and re-offered as before. Mutation: trends.js as it was fails it.

**`analyse(..., { now: 0 })` stamped the report with the clock: `made: opts.now || Date.now()` read 0 as no time given (the reporting review, round 2).** A number given is the time now, 0 included (`typeof opts.now === 'number'`). `main` passes no `now`, so a built report is stamped as before; the suite's reports, all built at `now: 0`, are made at the epoch, which also ends the flake its no-dropoff check worked round (a clock whose milliseconds held "742"). `targetLine`'s own `now > 0` is left as it is: there a time is a bound on which row's target counts, and the suite's targets depend on it. tools/report_check.js has the same `opts.now || Date.now()` and its suite's `now: 0` leans on it (the days since the newest offer), so it is not changed here. Checks: tests/placesreport.test.js 518 → 519 (`now: 0` gives `made` 0).

**journal.html asked /api/status twice every time it opened, for the same bytes.** `askInCar` (the orders in the car) and the check that hides ◂ Live on a copy with no camera each made their own fetch. They share one now: askInCar keeps the promise it asked (`statusAsked`) and the link reads that answer. Check: rpi/test_offerspage.py 'journal.html asks /api/status once as it opens ...', counted at the network, and the answer still hides ◂ Live; journal.html as it was counts 2 and fails it.

**The offers page's tabs said nothing of what they opened, and could only be reached by tabbing through all seven.** Each tab is a `role="tab"` button with no `aria-controls`, so a screen reader announced "tab, 1 of 7" and nothing of its panel; and none of the arrow-key movement a tablist promises. Each tab now names its `tab-*` panel (All names all six), the picked tab is the row's one Tab stop, and the arrows, Home and End move the pick over the tabs that are shown (lite hides Trends), wrapping at the ends, the focus with it. Check: rpi/test_offerspage.py, the panels named and there, and seven presses walked; journal.html as it was fails both (no panel named, the arrows moving nothing).

**Dead weight on the pages, and a comment that put map-view.js at "a few kB" when it is over 300 kB (the review of the pages).** journal.html's `rateStat()` was called by nothing; `.empty-msg` in its parked-reading rule styles an element only ui.js makes, on the keypad page (the rule in styles.css that ui.js uses stays); map.html's `.pin-label` and styles.css's `.key.flash` matched nothing any page writes. Each re-grepped across every page, script and suite before it went. The comment over journal.html's `<script src="map-view.js">` now says what the file costs: over 300 kB, the largest script the page loads, parsed on every open.

**The offers page made a new date formatter for every clock time it printed (the review of the pages, round 2).** `clock12` and each row's "Read at" called `toLocaleTimeString` with options, which builds an `Intl.DateTimeFormat` per call: 1,405 on pressing All over an invented 15,000-offer journal. Now three are made once (`CLOCK12`, `READ_AT_DAY`, `READ_AT_TIME`); the words are identical over 90,072 instants in six locales and three zones, and a stamp no clock can read still says "Invalid Date" (`clockWords`: `format()` throws on it, and the first try blanked the page). The All press's longest task at 4x throttle: 1,213 ms → 840. Check: rpi/test_offerspage.py '[clock formatters]', every formatter counted over 120 rows; the old page fails it.

**Pressing All rebuilt all 300 offer rows whole, folded details and all (the review of the pages, round 2).** 16,584 of the page's 40,600 elements sat in rows nobody had opened. `offerRow` now writes the summary and `offerBody` the rest when a row first opens (`fillOffer`): in the summary's click, before it opens; on a `toggle` caught on `#log`; at once in `openOffer` where the page reopens one. Nothing reads a folded body (chips, search and CSV read the offers). Opened rows are byte-identical to the old ones; opening costs about 1 ms. All press: 24,016 elements, longest task 840 ms → 700. The pairs list is left eager: suites read it right after `open = true`. Lost: find-in-page no longer opens a folded row. Check: rpi/test_offerspage.py '[lazy rows]' (no folded body; a script-opened row built once on its toggle); that suite now opens rows by a press on the summary. The eager page fails it.

**A folded offer row's tags could push the page sideways on a phone (the review of the pages, round 2).** `.offer .tag` was `flex: none`: at 360px a "during a job" row ran 11px past its summary, and at 390px two tags made the page 397px wide. A tag now shrinks with an ellipsis, and `.meta` shrinks a thousand times faster, so a row that fitted is drawn as before, its tag whole. Check: rpi/test_layout.py '[row tags]', the widest invented rows at 360 and 390px: no sideways scroll, clocks whole, ✓ 52px, tags drawn; the old CSS draws them 420px wide. Seen, not done: at 360px the Strategy tab's `#ppm` table makes the All view 378px wide.

**Whether $/mi would serve better "when traffic dies down" had no answer off the record; the places report's Strategy tab now replays a $/hr line against a $/mi line in the record's own quiet and busy hours, held out by shift day (the owner, Nov 2026, report-only).** `tools/strategy.js` (section 8: `quietOf`, `quietSplit`, `quietLines`; `dayScore` now shared with `heldOut`), `tools/report/render.js` (`QUIET_PART`), `tools/report_check.js`, `journal.html` (`#toQuiet`), `tests/strategy.test.js`, `tests/placesreport.test.js`, `tests/reportcheck.test.js`, `rpi/test_offerspage.py`. The owner asked whether the reporting showed the spread of $/mi and whether it "might make more sense to use that when traffic dies down"; the spread was already drawn, a $/mi accept rule and a line tuned to the hour are both Settled, and he agreed to an analysis instead. *Which replay:* the Settled figures came off advice.js `replay`, whose $/mile variant was never kept; section 3's curve is that walk in renewal form with measured time (card minutes x the timed orders' real ÷ card ratio at each line, GPS ÷ card miles for the running cost) and already carried a $/mi curve, so each half is section 3 itself, not a second replay. *The split* is read off the record: each clock hour's offers seen free over its free hours, pooled over every shift day; quiet is the quietest hours that together hold half the free time, busy the rest. Offers per free hour and not card minutes per mile, because a card's minutes ran 23 + 1.00 x miles on the measured week, so an hour's minutes a mile is its trip lengths, not its roads; the clock hour and not weekday x hour, which comes off one date a cell (the refused weekday term). *In each half* the best $/hr and $/mi line in sample, then each kind picked on the other shift days and scored on the one left out with those days' ratios; the held-out days resampled 400 times for a 95% interval on each and on the $/mi-less-$/hr difference; net where the rows carry a running cost, gross otherwise, said. *The verdict* — "do favour a $/mi line", "do not", "do not clearly" (the interval spans zero), or "not enough timed trips yet" — needs 5 shift days with free time in the half and 10 timed orders of its own (twice the ratio floor: the two lines keep different cards, whose ratios both have to be measured). *Card against real*, the owner's idea underneath: real ÷ card minutes by the split, quiet less busy resampled by day, a verdict only where each half was timed on 5 days (a half timed on one evening came out certain of it). Drawn on the places report's Strategy tab after the $/mi curve (`#s-quiet`, the split hour by hour and card against real folded under it), under "Reading only" and that the Settled refusals stand unless the owner revisits them with this evidence; it resamples hundreds of times, so it is built nightly on the NucBox, and the offers page's Strategy tab has a way to it after the $/mi tables wherever the report's own link goes. `tools/report_check.js` prints each half's clock hours, counts, figures and verdict word, so the nightly checks page carries it. Nothing on the rig, the verdict, the target or the panel reads it; lite refuses `/api/placeslink`, so the link stays hidden there, and `light` (`/api/gold`) works none of it out. Checks: tests/strategy.test.js 137 → 170, on invented February journals worked by hand — quiet hours where long cards run 4x their minutes and short ones are honest (in sample and held out $17.25 against $20.70, the $/mi line), the busy mix in both halves at 0.8 of the card in quiet (the $/hr line by $2.51, the card overstating quiet trips 0.80x against 1.00x), six quiet orders on one night (no verdict, said), one lucky night (in sample $28.08, held out $26.99), nights that disagree (−$0.82, interval −$2.41 to +$1.49, no verdict) and a $2.03 lead whose interval crosses zero (no verdict); eight mutations each killed by name (lines picked with the held-out day in, the split upside down, each floor, the interval ignored on either side, every timed order for a half's ratio, gross with a running cost). tests/placesreport.test.js 525 → 529, tests/reportcheck.test.js 22 → 24, rpi/test_offerspage.py 722 → 725; each fails with its drawing, line or link taken out. Commits a61ad00, b820e17, bc9e344. Not yet run on the real journal, so no figure of the owner's is recorded.

**Whether rides paid more than their cards could not be read anywhere: the Money tab summed every trip as one, so a rider's tip after the trip and a delivery's tip already on the card were averaged together (the owner, Nov 2026: "I am curious if driving passengers pays more than the card suggests. All are almost under 1 $/mi but tipping can change that quite a lot.").** **Now** a "Rides vs deliveries: what the card said and what was paid" block sits under "Paid against the card, across the range", drawn and hidden with it: `earnings.js ridesVsDeliveries(entries, records, {from, to, offers})`, pure and exported, over the matched trips in the range (rangeSummary's `momentOf`), canceled ones out, and `kindWords` for its one plain line. *Which kind* (`tripKind`): Uber's own ride word (`ride`, from parse); else a "Delivery", Eats or courier line is a delivery whatever the card; else the card's shape as the offers page's Rides and shop orders split reads it, two legs or more and no shop chip (the record's `card.legs`, else the offer row's `legs` and `shop`). Uber's word is put first because the card's legs are the OCR's and the line is Uber's account of what was done. *Per kind:* matched, settled (a tip figure or no tip line) and pending — a tip still processing is counted and left out of every paid figure, never a $0 tip; the card's $/mi; paid before the tip (the total less a settled tip; surge and Uber's other parts stay in) and with it, over **Uber's miles from the earnings line**, and with it over the card's miles; the tip's share of the total paid, its median lift in $/mi and the trips it lifts by `TIP_LIFT` ($0.25/mi) or more; paid less card per trip, as a share of the card and per card mile, each a median with **advice.js's own `medianCI`** (the order-statistic 95% interval, now exported with its floor `TARGET_CI_MIN`, not a new one); real $/hr over the rig's timed minutes, the card's $/hr on the same trips beside it. The figure per mile is over the card's miles, so it is the money alone: Uber's miles and the card's may count different stretches (whether a ride's drive to the rider is in is not known from a screenshot). Under `KIND_MIN` settled trips (8, the interval's own floor, so a kind with a median always has its interval) the kind prints no median and the line says "too few settled rides yet (3, under 8)". A strip per kind, card hollow against paid-with-tip filled (told apart by fill, not hue), the median a tick, the axis to the 95th percentile's next half-dollar with dots past it counted; the table above it is its table view. The records CSV gains `trip_kind` at its end, the same rule written as journal.html `tripKindOf` and tools/shift_report.py `trip_kind` (the two column lists held equal by test_shift_report). The upload says beside its button "Pick all of a day's screenshots at once", which `<input multiple>` already did. Descriptive only, said in a line under the block: nothing reaches the verdict, the target, the panel or any rule, and nothing is a $/mile rule or a payout floor (AUDITS.md, Settled). Lite refuses `/api/earnings`, so the earnings box and the block inside it stay hidden there. On the invented data: rides +$0.50/mi over their cards (n=10, 95%: +$0.25 to +$0.63), tips 40% of what they were paid and lifting every ride by $0.25/mi or more; deliveries $0.00/mi (n=9), tips 3%. Checks: tests/earnings.test.js 270 → 286 ([kinds]: the kind rule each way, pending counted and left out, the tip's share and lift, the medians and intervals by hand, $/hr only where timed, three rides too few, no earnings, the range); rpi/test_offerspage.py 722 → 737 ([rides paid], a real server each way at 360px: the words, counts, table, strip, CSV column, three rides, no earnings hidden, the upload line); tools/test_shift_report.py 294 → 296 (trip_kind and its place); rpi/test_lite.py +1 (the box and both blocks shut under lite, and there in the full program). Mutation-tested: the pending exclusion, Uber's delivery word (in earnings.js and in the report), the shop chip, the tip taken off the base, the thin floor and the report's CSV column, each put back to a named failure.

**Uber's ride product was printed on every ride card and kept in the raw text, yet no field held it, so the offers page could only guess a ride from two legs (the owner, Nov 2026: "can the offers page have an option to select uber rides specifically? Usually marked as uber x, etc. I imagine that information is already captured?").** Both parsers now read `product` (`ride_product` / `rideProduct`), the earnings screen's names (earnings.js RIDE) in a short form: UberX, UberXL, UberXXL, UberX Share (also Share and Pool), Comfort, Comfort Electric, Black, Black SUV, Pet, Green, WAV, Connect, Assist, Premier, Select, Reserve, Priority, Electric. Null where none is printed, never UberX by default. Anchored as the cards print it: directly before the payout the reader chose (the Exclusive or Early look tag and an add-on's plus may sit between), or opening the text with the tag after it; never on a DoorDash card; X, XL and XXL only after "Uber" ("Uber X", "Uberx", "uber xl" all read). Over the corpus's 756 texts it names 16, all UberX and all real ride cards. The accumulator keeps the first product any frame read, so a frame scrolled past the top line does not lose it; journal.py writes it on the row beside `app` (and journal-client.js on the phone's). A row from before the field gets the parser's answer off its kept text on the server's fold (`rowProduct`), marked `productFrom: 'text'`, or null — on an invented record that fills 4 of 6 old ride rows (the typed one and the one cropped below its top line stay null). The page: **All · Rides · Deliveries** chips, a chip per product in the range under Rides, the product as a row tag, "ride by card shape" counted apart, the choice kept in this browser's storage; the kinds chart counts a printed product as a ride whatever its legs read; a "Rides against deliveries" block on Strategy draws each kind's card $/hr and $/mi spread (quartiles and top tenth, with counts), and the orders taken and timed off their records' own money, with one plain sentence or "too few rides yet" under five; the every-offer CSV ends with `product`. Descriptive only (Settled: no $/mile rule); nothing reaches the panel. Not done: no F_RIDE bit in trends.js's packed flags (512 is free, but no Trends view would read it). Checks: the corpus's 11 new cases and the four verbatim UberX texts now expecting it (Comfort Inn, Green St and Black Rd, the priority chip, a lone XL, a DoorDash card among them; with the DoorDash guard, the top-line rule or the payout anchor taken out, one or two fail each); test_accumulate (2), test_journal (1), test_server (5, the back-fill), tests/trends.test.js (the column), rpi/test_offerspage.py '[rides]' (18: the chips, product chips and counts, Best $/mi inside UberX, the choice kept on reopening, the kinds chart, the sentence and spreads, 360px).

**Four ways the Strategy tab's money and time figures counted what other pages left out (the codebase review's strategy-money package, Dec 2026, report-only).** `tools/strategy.js`, `tools/report/tables.js`, with one-line wiring in `tools/report/io.js`, `tools/report/whenwhere.js` and `tools/places_report.js`. *A guessed amount:* `cardVsPaid` never asked `amountGuessed`, so an earnings line read as "S2210" and guessed at $22.10 went into card, paid and difference by app, restaurant and block while `rangeSummary` and `compareOf` left the same trip out; checked on invented entries, `rangeSummary` said compared 1, guessed 1 and `cardVsPaid` said n 2. Now counted as `guessed` after the pending check, in rangeSummary's order, and named in `paidLines` ("1 amount read without the decimal point, left out"). *An unread pay:* `timedOf` joined an order to its card with no `Advice.trustworthy`, so a payUnread row (withPay keeps the misread pay and nulls perHour) had `panelRate` rebuild a card $/hr off the misread: a $1.68 Boost+-only card made a $0–15 band of its own. Now counted as `untrustedPay` (not `untrusted`, which `analyse` already uses for offers and would have overwritten) and left out, its hold kept; goldOf's orders-paid line sums only taken cards whose pay was read cleanly (`payTrusted`, a trustworthy row with a pay: not `ph`, which a clean pay with no perHour and no card minutes lacks though the line divides by shift hours) and counts the rest beside. *Clocks carried together:* each order is timed Took to its own end, so two in the car at once each counted their shared stretch; four invented pairs (20 card min, $15, a 30-min clock, the second taken 10 min in) read 1.5 and $30/hr where each pair ran 1.0 and $45/hr. An order marked `together` (the caller's own mark, or carried 2) is now out of the ratios, r(T), the medians and the slices, counted on every section-2 row and in the summary, its hold standing; `strategyOrders` marks both orders of a pair off their overlapping time in the car, since the one dropped last says carried 1. Overlap is the caller's call and not analyse's: this file's own quiet-hours fixtures time orders a second apart, and whether two orders shared the car is a delivery question each report rules on. *A trip accepted on the phone:* only a Took made a hold, so cards during a trip Uber's earnings screen matched with `source: 'offer'` read free, and section 7 called the good ones let go. `uberHolds` now holds the car from Uber's start for its minutes, moved onto the rig's clock by the match's `offsetS` with score()'s sign (rig = Uber + offset), skipping a canceled trip, an offer with a Took and one past `HOLD_MAX_MIN`; counted as `heldByUber` and said beside the busy count. Uber's minutes ran 9 to 13 short of the rig's on the one evening compared, so it under-holds a little, and says so. The hold starts no earlier than a millisecond past the card's own sighting (the match's `offeredAt`): Uber's start is a truncated minute and score() takes a sighting up to 10 min after it, so held from Uber's minute the card that began the trip sat inside its own hold; on twenty invented cards three minutes apart, one seen 19:21:20 and accepted on the phone against a trip Uber started 19:21, free went 20 to 11 and held 0 to 9, that card among them, and a card between Uber's start and it read busy. Now 12 and 8, and a clamped start not before the finish holds nothing. The places report's `heldOf` takes the same holds where it has earnings, so the Busy tables' spells and the waiting line agree (io.js now loads the earnings before the spells). Not silence read as an accept: the card stays 'phone', neither taken nor let go. `tools/report/render.js`'s section-2 column now reads "carried with another, left out", since it is counted beside `timed` and no longer inside it, and the Busy tab's note names the phone trips the spells now cut out. Not done here: the shift report's own half of the first and third (P7), and the server's `cardVsReal`. Checks: tests/strategy.test.js 170 → 196 (each new check failing on the code before it: the guessed entry against `rangeSummary`, the payUnread order and the unpriced gold take, the eight stacked orders through `strategyOrders`, the six alone beside them at $20/hr where the eight pulled the median to $30, and the phone trip turning G1 from let go to busy with ten minutes off the free hours, the offset's sign held both ways; the phone card free and the 8 after it held, the card before it not busy, the hold from just past the sighting in strategy and the places report, and a clean pay with no $/hr kept in the orders-paid line); rpi/test_offerspage.py's Gold tiles, whose invented phone trip now holds 24 minutes ($21.51, $20.68 and $0.83, from $21.59, $20.74 and $0.85); tests/placesreport.test.js 529, tests/reportcheck.test.js 24 and tools/test_shift_report.py 296 unchanged.
**Close the shift never put to the driver the cards Uber's earnings screen said were taken, so those known jobs sat outside every earned figure (the codebase review of Dec 2026).** A trip the matcher tied to a card with no Took (`source: 'offer'`, "accepted on the phone") was printed on the Money tab as "not counted as taken" and nowhere asked about: the review listed only Advice.labels, the cards the panel cleared, so a PASS card was not in it at all and an ACCEPT card was asked like any other with nothing saying Uber had paid for it. Every earned figure reads the tick (trends.js rowsOf's taken is `accepted` alone; shiftSummary and Advice.runs' occupancy the same), so those trips were missing from earned per online hour and the week card and counted as idle time, while strategy.js's Gold section counted them as accepts. **Now** `showReview` asks about them first (`paidUntaken`): each Uber trip matched or picked to an offer row of the day with match source `offer`, the row not ticked, one per card, newest first, "Uber paid $X" under its card (no amount where it was read without its decimal point), then the panel's own cards under their own heading, a card in the first group never asked twice. Took and Passed are the same buttons through the same `mark()`, `via: 'review'`: the mark row only, never an order in the car. The group says that Passed is the driver's word on the card only and leaves the earnings match as it stands (a passed card is no longer a candidate the next time that day is matched, unless the driver picked it). Silence is still never an accept (AUDITS.md, Settled): nothing is marked until a press, and a trip left unanswered stays out of every earned figure as before. DoorDash's earnings screen is not read, so the group is Uber's alone. Two smaller faults went with it. `phoneRecords` built a phone-accepted order's card from pay, minutes and miles only, so the records CSV's `trip_kind` (tripKindOf) called a two-leg card with no ride word 'delivery' while earnings.js ridesVsDeliveries, reading the offer row's `legs` and `shop`, called the same trip 'ride'; the card now carries the row's legs and shop. And both `Earnings.rangeSummary` calls (the Money tab's paid-against-card summary and the Trends week card, through `money:held`) are now handed the window's taken runs as `opts.runs`, so an earnings.js that counts a rebuilt run with no trip as taken can say "5 of 20" over the days before the order records instead of "5 of 5"; an older earnings.js ignores it. Measured on an invented journal (a PASS card and an ACCEPT card matched with no Took, a ticked card matched, an unmatched ACCEPT card, a DoorDash trip, a run put down by Drop): before, the review listed the unmatched card and the ACCEPT card as panel cards, the PASS card not at all, the CSV called all four phone records 'delivery', and rangeSummary was handed no runs; after, the two paid cards first and the unmatched card under the panel's heading, Took on the PASS card appending exactly one row (`mark`, accepted, `via: 'review'`, no `inCar`), the earnings match unchanged after Passed, the CSV 'ride' for all four, the run handed to both summaries. Checks: rpi/test_offerspage.py 758 → 773 ('[paid review]', 15, against a real server; 12 of them fail on the old page). Invented throughout. Not mutation-tested beyond that run against the old page.
**No page divided what Uber's uploads say it paid by the hours the rig was online, so whether a shift paid was a figure nowhere (the codebase review's true-paid-per-hour, Dec 2026, report-only).** The week card's "earned per hour online" is the card pay of ticked takes, a floor short of every tip, surge and phone accept; the Money tab's daySummary and rangeSummary say what each trip paid and never divide by time; `grep` found no paid-per-online-hour anywhere. The review's fix as first written would have flattered and understated at once, and the verifier said so: every trip read over `onlineHoursBy`. On the invented test week, trips driven with the rig off mixed in read $12.19/h where the trips that started online paid $10.42/h, and a day online with no upload counted as $0 read $8.52/h. **Now** trends.js `paidOnline(entries, runs, rows, opts)` counts a trip against the hours only where its start (earnings.js `startMs`, handed in, moved onto the rig's clock by the match's `offsetS` with score()'s sign) falls inside a run of scanning; the rest are "trips outside a recorded run", counted and summed apart, in no rate. A driver day is uploaded where an Uber trip under its heading was read; a day online with none is unknown, not $0: listed, its hours out of the day's, the block's and the range's rate, the figure called partial. Amounts as daySummary reads them (a guessed amount left out and counted, a tip still processing counted short and said so, a canceled trip at its fee). By day, and by weekday × three-hour block (BLOCK_NAMES) over uploaded days only, a trip in the block it started in. Hours online and trips beside every rate, `thin` under `PAID_FLOOR_HOURS` (GOOD_FLOOR_HOURS, 2) or `PAID_FLOOR_TRIPS` (5). Uber only, since no DoorDash earnings screen is read: DoorDash's ticked card pay over every hour online sits beside it, worded as a floor, with the hours said to be shared. A range's window opens inside a driver day, so that day is left out whole rather than read as trips outside every run. journal.html: a line on the Trends week card ("Uber paid / hr online", after paid-against-the-card) and a fold under it (`#trPaid`) with the range's figure, coverage, tips, the outside trips, DoorDash's floor, and the two tables; over `got.allRuns` and `got.all`, never the left-out rows, since a trip cannot be left out with its special day; earnings.js fetched once where the Money tab has not (it does only for a matched trip). Off in lite with the tab (/api/trends is lite's refusal). Descriptive only: no verdict, ruler, line or target reads it (Settled: no tuning the line to the hour). Not done: the "rig likely off" greying of offer statistics (unmatched-trips-coverage) beyond naming the trips outside a run. Checks: tests/trends.test.js 224 → 241 (an invented week with Thursday online and no upload, Friday with a trip after the rig went off, a guessed amount, a pending tip and a canceled fee, the 1 Nov night of five real hours with its small-hours trips on Saturday, Wednesday uploaded and never online; the blocks, DoorDash's floor with an untrusted take apart, the offset moving a 17:56 trip inside, the cut first day, and the page's wiring and words); each fails on the code before (no `paidOnline`, no `#trPaid`). Checked by eye on an invented 30-day journal in a phone-width browser.

**The trip a run's first card began was stamped before that run opened and went on paid-per-hour's "rig was off" line (the paid-per-hour review, Dec 2026, report-only).** `paidOnline` placed a trip by Uber's printed start plus the match's `offsetS`, as if `offsetS` were the whole gap between the two clocks. It is not: earnings.js takes a sighting from `START_EARLY_FULL` (2) min before to `START_LATE_FULL` (10) after Uber's start as the rig's ordinary lag behind the phone, and `offsetS` is only the median of what fell outside that band, 0 for a match inside it. A run is first card to last card (trendsOut), so the trip its first card began, a few minutes earlier on Uber's clock, fell before the run: an invented run from 18:05 with Uber's 18:01 matched to the 18:05 card, `offsetS` 0, read inside 0 and outside 1, and the page put it down to the rig being off. Every run Advice.runs opens after a phone-accepted trip does the same, so the rate read low and the outside count high, the same edge strategy.js `uberHolds` met from the other side. The test week's 17:56 trip had `offsetS` 300 standing in for the whole gap, which earnings.js never hands out, and that is how it got through. **Now** `placeTrip`: a trip matched or picked to a card is placed by the card's own moment on the rig's clock (`offeredAt`, else its Took), a minute either way (`CARD_SLACK_MS`: the run opens at its first card's reading in the fold while the match times the card by its first sighting, and a card is up well under a minute); any other by Uber's start plus `offsetS`, inside where a sighting anywhere in score()'s full band would lie in a run, and no wider. The block is credited by that moment clamped into its run, so a trip placed at 17:58 against a run from 18:05 is the 6pm block's, which has the hours. The page hands in earnings.js's own band (`bandMin`); `PAID_BAND_MIN` is the fallback, held equal to it by a test. With it, the fold hidden for a range with no upload now clears its "How this is measured" entry, which it had left explaining a section no longer on screen. Left as it was: a canceled trip with no amount read stays under "no amount read", since earnings.js reads Uber's $0.00 as 0 (counted canceled at $0) and drops an entry whose amount it could not read, so a null there is a misread and not a free cancellation. Checks: tests/trends.test.js 241 → 245 (an invented Tuesday run from 18:05:30: the first card's trip, the last card's on the run's end, an unmatched trip inside the band and one the offset moves into it all inside; an unmatched 17:50 and a card seen 17:40 outside; their blocks; the offset alone; a run from 18:12 leaving Uber's 18:01 out; the page's band and the cleared entry), the test week's 17:56 trip rebuilt as matchDay builds it (its card at 18:01, `offsetS` 0); each fails on the code before.

### The advice

**The page said where to draw the line and never what holding one costs.**
A line is a decision about WAITING and nothing priced the waiting. What makes
that worth pricing is that offers are not scarce: 1,140 reached this rig over
26 hours of scanning, **43 an hour, 81% of them less than a minute after the
one before**, and genuinely distinct — only 1.1% of consecutive pairs share a
payout, 3.6% share both ends. Declining costs seconds, so the line is the whole
game. Three things now sit under the recommendation, all off offers already in
the journal:

  - **What each line takes and what it costs.** At $20, 24% of offers clear it
    and the next is 2 minutes off; at $25, 9.4% and 6 minutes; at $35, 2.3% and
    28 minutes with a 2.6-hour tail. Measured inside runs, so a break is never
    a wait. The lines are the DRIVER's target and steps either side, not a
    fixed ladder — a table that ignores the number in their settings answers
    somebody else's question.
  - **The line set against the line kept.** $25 in the settings against a
    median $30.20 actually ticked — the top 4.8% of what came past, worth about
    $3/hr in the replay. Silent when nothing is ticked: the median of what
    merely arrived is the market, not a decision.
  - **Where the clock went.** 13.6 of 26.4 scanning hours carrying somebody, so
    48% of the time the car was empty. Intervals MERGED, so a stacked pair
    occupies the clock once (summing durations gives 15.5 h and 59% busy), and
    the clock runs to the end of the last trip rather than the last scan, which
    is `replay()`'s own stated rule.

*The idle figure is a ceiling and says so.* An unticked trip is
indistinguishable from a break, so `unexplained()`'s silence count rides with
it. **With no ticks at all the figure is refused outright** — the first version
announced "100% of the time it was on, the car was empty" over a driver who had
simply never pressed the tick, a false headline over a true caveat. Caught by
the offers-page fixture, which has no ticks in it.

*And the closing sentence of the working had to change.* It said what a driver
would earn an hour "depends on how much of that time was driving rather than
parked, which the scanner cannot see" — which was true until the paragraph
above it started reporting exactly that. The scanner still cannot; a tick can,
for the trips that got one. Left standing it would have denied a number printed
four inches above it, which is the fifth fault class.

**Two acceptance rules were tested against the replay and both lose.** Recorded
here because both are things a driver would reasonably try.

  - **$/mile costs 24% against $/hr.** Same shift, same replay: best $/hr rule
    $19.80/hr at a $22 line; best $/mile rule $16.03 at $1.00/mi; a payout
    floor $14.25, barely above taking everything at $13.94. Combining did not
    help — $/hr >= 20 AND not a shop order came out at $19.18, below $/hr >= 20
    alone.
  - **A line per hour overfits.** In-sample the 12-3am block wants $30 and
    earns $29.64 where a flat $22 earns $24.63, which looks like $5/hr left on
    the table. Leave one night out, fitting on the other four: a line per block
    $19.50/hr, one fitted flat line $18.93, and **a plain $22 fitted to nothing
    $19.76**. The fitted line is worse than the unfitted one. Night-to-night
    swing is $13.92 to $27.06 and swamps the tuning.

None of these model the drive to the pickup — `toPickupMinutes` is null on all
1,166 rows — so the absolute figures are optimistic. The comparisons between
rules are fair; the omission falls on all of them equally.


**The threshold and the headline counted different piles.** `bestAt` reports
`offers` as what the replay walked — rows dropped with their single-offer run
are not evidence it used — and the ready gate went on testing `rows.length`. A
window could be refused by the number it printed and admitted by a number it
did not. Both now ask the walked pile, and the refusal carries `setAside` so
the page can reconcile its own two counts rather than leaving a reader to find
the gap.

**`sure` was the one clause stated without a hedge, on a figure that may be a
ceiling.** `state` has been capped for the uncosted case since it was written;
`sure` compared the same two kinds of money and said "beats finishing alone"
anyway — in the one clause the 3.5" hat has room for. Withheld now when the
OFFER is the gross side, and deliberately **not** when the held job is: that
direction understates, which is the safe one and not worth losing a true claim
over. The asymmetry is worked out in the comment at the `offerGross` line.

**"Held at every threshold" was printed as "the same line comes out".** The
stability check allows the recommended figure to wander by `UNSTABLE_SPREAD`
across the six ways the recording is cut into runs, which is $6 — a fifth to a
third of the line itself on the targets this driver sets. The offers page
claimed the line never moved over all of it, in the one sentence whose job is
to say why the number can be trusted. It now says where the line actually went
and by how much, and keeps the strong wording for the case that earns it.

The threshold was deliberately **not** tightened: a line steady to within a few
dollars over six different cuts is a real finding, and the refusal above it is
for when it is not. The fault was the wording. The case is common — over a
thousand synthetic markets, 104 came out answered with a line that moved, 49 of
them by $3 or more — and the fixture that pins it is a shared generator in both
`tests/advice.test.js` and `rpi/test_offerspage.py`, whose line is $24 at the
two shortest cuts and $30 at the other four. If that generator is ever touched:
Python's integers are exact and a double is not, so the JS side steps the LCG
in `BigInt` or the two ports walk different markets.

**Occupancy was asked of the previous row rather than of the shift.** `runs()`
and `unexplained()` measured each gap from `freeAgain(rows[i - 1])`, so a single
card scanned during a tagged trip threw the rest of that trip's length away.
Measured, on a tagged hour-long trip with an offer glimpsed at five minutes and
the next arriving at fifty-eight: the run split, the offer after the trip was
dropped as a run of one, and a silence was counted against the one stretch that
was tagged — so the page asked for a tag on the trip that had one. Without the
mid-trip scan the old arithmetic was right, which is backwards: a row being
*seen* made the record worse. `busy()` had it right all along, which is why
`occupancy()` now exists and all three read it.

**What a card turns into, and what holding out for a line paid, measured
offline (7 Nov 2026).** The owner: "being able to know what is a good $/hr and
$/mi metrics to expect would help decide which offers to take and which to
decline." The replay above answers which line earns most at the cards' own
minutes; nothing said what a card of a given $/hr had actually turned into, or
priced a line with the measured time in it. `tools/strategy.js` does both, for
the NucBox report's Strategy tab (`tools/places_report.js`) and the end-of-shift
report's `--strategy` (`tools/shift_report.py`, which runs it under node rather
than keeping a Python copy), and each report hands it the orders as its OWN
rule timed them — the module never decides whether an order was delivered.

  - *The curve is a renewal model, not a second replay.* Free time is the
    shift (every card seen and every hold, joined across silences under
    `SHOWN_AT`) less every hold; λ(T) is the cards at T or more seen while
    free, per free hour; effective $/hr(T) = pay(T) / (1/λ(T) + time(T)) =
    P / (H + r(T) × C / 60), with time the card's minutes × the measured
    actual/card ratio r(T). r is taken over the timed orders whose card was at
    T or more, because picking high $/hr picks optimistic minutes (the
    re-timing entry in Settled): one ratio for every line flattered the high
    ones. Minutes times a ratio of minutes is `refigured`'s scaling, not a
    pace.
  - *A thin point is never the best.* Under `TARGET_OFFERS` offers at a line
    it is drawn hollow and kept out of the best and of the flat region
    (within `PLATEAU`, now exported from advice.js so both call one width a
    plateau). On the hand-worked fixture in `tests/strategy.test.js` the $26
    point is 22.50 on 10 offers against a best of 23.48: one more thin card
    and the tail would have "won".
  - *The per-block curves carry their own held-out check.* The Settled entry
    against a line per hour is run again on the record in hand: fitted on the
    other shift days, scored on the one left out, a line per block against
    one line. On the fixture whose answer is worked by hand, one line $26.34
    an hour on shift, a line per block $25.71, everything $18.62.
  - *What is not counted*: a card read twice (one per id, seen at its first
    reading), an untrusted card (it still says the rig was on), a card seen
    with an order in the car or an add-on card (not a free driver's choice),
    a card alone in a silence, an order with no time at the door, one put down
    in under 0.3 of its card, one whose clock stepped or ran past four hours,
    and every approximate point: nothing in the module reads a position.

What it does not see, and says: stacking (the curve is a driver who takes
nothing while carrying, so it reads low by what stacking earns); an order with
a Took and no drop row is free time in the NucBox report (takenRuns never lists
it); the miles between orders cost nothing on the net curve. How much record a
±$2 answer needs is arithmetic on the one measured week's night-to-night swing
($13.92 to $27.06): about 25 shift days, and 20 timed orders for a ratio inside
about 10%. Under 10 shift days, 12 timed orders or 20 free hours the summary
says "thin". tests/strategy.test.js 80, tests/placesreport.test.js 308 → 326,
tools/test_shift_report.py 233 → 244.

**Twenty tabs in four rows of pills, under a banner taller than a phone (the owner, 7 Nov 2026, who reads the report on a phone and a laptop: "consider how the page and tabs are laid out, is there a better format for all this information?").** Measured on a report built from invented fixtures (886 offers, 24 shift days) in headless Chromium: at 375px the first screen was the title and the four-paragraph banner, the twenty tabs wrapped below it, and the Strategy tab ran 7,270px of fourteen wide tables; the curve, squeezed under a 520px floor, scrolled sideways inside its box with the best line usually in the hidden half; and a hash changed after load (a link inside the page) did nothing, because the page read the address once. Reorganised, nothing cut, in `tools/places_report.js`:

  - *An Overview opens the page (`#overview`).* Tiles for the best line and its flat range, $/hr on shift gross and net, offers per free hour, card against actual, the typical offer, and the record with the Strategy tab's own "thin" sentence and the time it was made — each a link to its tab, its n under it — then the Strategy tab's best-line sentence word for word, the curve drawn small, time of day as bars, the Targets tab's town lines word for word, the share unplaced, the old banner whole, and every tab under its question. **It computes nothing**: every figure is picked out of the report object, so it cannot disagree with the tab it points to. The time-of-day bars are each block's own best line from strategy.js's slices, one colour, said to be point estimates with no test between them, beside the held-out check — the Settled entry against a line per hour stands.
  - *Grouped by question* (GROUPS): What to take, Where & when, Record, in a sticky nav of groups over the chosen group's tabs; under 480px the four groups share the width (in one line they needed 384px of a 343px column). Every old hash still opens its tab, an id inside a tab opens it there, and the address is read on every change. The Hours picker shows only on the tabs it reaches; every other tab keeps the banner's gist in one line.
  - *Folds*: the long tables sit in `<details>` under their headings, open as written (a laptop, or no script) and shut by the script on a phone. The name column stays put while a table scrolls. Rows under their floor in the Strategy tables are muted.

The Targets text, which is the offers page's word for word, is untouched; so is every figure, rule and floor. At 375px the Strategy tab is now 4,358px with its tables folded, the Overview's tiles are the first screen after the title, and no tab scrolls the page sideways (screenshots at 375 and 1280, light and dark, were looked at and not kept: the fixtures are invented but the page is a report). Checks: tests/placesreport.test.js 326 → 358, three order checks rewritten for the groups, and in Chromium (skipped where playwright is not) the hashes, the groups, the Hours picker, the folds at both widths, no sideways scroll and no script error offline. Not done: the ranked dot plots still scroll inside their box on a phone (their names need the width), and the Map still needs the internet.

**`Advice.busy` asked every pair of rows, though only ticked rows can count (the review of the pages, round 2).** It now finds the ticked rows once and asks only those, in the same order, the row itself skipped: `into` and `stacked` byte for byte as before, over the whole window still (Settled: do not narrow it). Node: 519 ms → 54 over 15,000 rows, 2,059 → 229 over 30,000; identical to the old file over 149 comparisons (no ticks, all ticked, overlaps, shared stamps, missing ids, seeded journals). Checks: tests/advice.test.js 475 → 486 with the next entry's, `busy()` against the whole join written out on six shapes, and a getter counting its tick asks (161,880 for 400 rows before; it fails).

**`costLadder` copied every offer, field by field, for each of its five rungs (the review of the pages, round 2).** It now copies once and writes only `cost` per pass; `usable` reads the copies and writes nothing, and `bestAt` sees only its rows. Node, an invented 15,000-offer journal: 223 ms → 96, output identical in the same comparison; only journal.html calls it. Checks: tests/advice.test.js, a counting `text` getter read once per offer, not once per rung (400 for 80 before; it fails), same table, offers untouched. With `busy`, the All press's longest task: 700 ms → 453.

### The server

**Every static file went out whole on every load, nothing but /api/trends was gzipped, and a throw inside a journal callback left its request unanswered (the server review, Nov 2026: eleven findings in server.js, each with a check that failed before).** Measured on the review's invented journal (12,000 offers over 60 days, 36,472 rows, 28.7 MB) on the container the suites run on, before at 9247f36.
  - *A validator* (`fileTag`, `holdsTag`): an ETag off the size and mtime serveFile's stat already takes, and a 304 for an unchanged file. `no-cache` stays, so sw.js's rule that the server's build wins still holds; a deploy moves the mtime. A reload of the panel's four files 976 kB → 0.7 kB on the wire, the offers page's five 1,167 kB → 0.9 kB.
  - *Gzip* (`gzipFor`, `sendGzipped`, `staticGzip`): the static text files compressed once per tag and kept (a file over 1 MB streams as it did; 4 MB kept in all, the oldest out), under a tag of their own; /api/journal, its CSV and /api/trends at level 1, on the thread pool. First load of the panel 976 → 320 kB, of the offers page 1,168 → 368 kB; /api/journal 30 days 4.7 → 0.58 MB for 19 ms of CPU, All 11.3 → 1.37 MB for 43 ms, the CSV 8.6 → 1.1 MB for 38 ms. Never for a loopback client (the Pi's own panel, the lite kiosk) and never under lite; `Vary: Accept-Encoding` on each; `GZIP_LOOPBACK=1` lets the suites stand in for the phone (tests/trends.test.js's T9 sets it).
  - *A finishing.json that does not parse* is said at boot and kept as `.bad`, loadHolding's rule. It was swallowed, and saveFinishing then removed it with every order row its watches were keeping.
  - *rowApp* remembers screenType's answer per row (a WeakMap, checked against the row's text): /api/trends?days=0 after an appended mark 195 → 143 ms profiled, rowApp 46 → 7 ms of it.
  - *One window* (`windowOffers` → {kept, beforeClock, hidden}, `shownOffers`) for /api/journal, /api/today, /api/trends and the Gold card, which had four copies: a row with no usable `at` is before the clock on both pages (the offers page counted it, the driving screen dropped it and said nothing).
  - *Store waits*: `storeHits` and `newestWaits` are the one copy of which stores a name at a pin can be, `percentileOf` replaces three hand-written medians (integer seconds, so the same answers), and `storeWaitOfHold`, which nothing called, is gone.
  - *`settingOn(name)`*: carryTwo and screenDrop, one reader of rpi/config.json's settings with one cache.
  - *townFor remembered by the card's dropoff and pickup* (`townOfCard`, exact, a map inside a map, cleared past 20,000 pairs): townFor 20 → 4 ms of /api/journal?days=30 and 46 → 11 ms of All, profiled; warm medians of 15, alternating with the build before, 151 → 129 ms and 355 → 323 ms (on a machine shared with other suites, where a second run gave 159 → 161 and 369 → 303).
  - *A throw in a request's readJournal callback* (its new `failed`, `failedRequest`, twelve sites): the handler's own log line and a 500, any lock the request holds given back first. It went to uncaughtException and the request hung. trendsOut's swallowed Advice.runs failure is logged.
  - *CLOCK_BELIEVABLE_UNTIL* by name at the six clamps that spelled out 4102444800000; *shiftKept* drops a day's /api/shift answer once it is past SHIFT_CACHE_MS.

Every answer byte for byte the same as at 9247f36 on the invented journal (/api/journal 30 days and All, its CSV, /api/trends, /api/gold). Checks: rpi/test_server.py 1512 → 1537 ('[serve]' 15, '[finish]', '[rowApp]', '[window]' 2, '[targets]', '[thrown]' 4, '[shift]'; what the server asks of offer-parser.js and map-view.js counted, the faults made and the reports still held counted, through a `-r` preload the suite writes — no seam in the server), rpi/test_lint.py 444 → 448 (every top-level function in server.js has a caller in its code, no median by hand, one reader of the settings, 4102444800000 once), tests/trends.test.js 221 (T9 with GZIP_LOOPBACK). Not mutation-tested. Left, as asked: route()'s split, startScanner's message handling, and carrying the fold forward across appends.

**route() held the mark handler and all eight of the journal's doors in 2,166 lines, 55 answers spelled out the same JSON header by hand, and what a scanner line means sat inside the closure that restarts the scanner (the server review's leftovers, Nov 2026: restructuring only, and no answer changed).**
  - *sendJson* (`sendJson(res, status, obj, extra)`): the 54 `send(res, N, JSON.stringify(…), …)` copies with the Content-Type literal, the six `json` header variables the POST doors kept for it, and ingest's `finish`, which was handed a string. `extra` rides after the type, as the copies with a Cache-Control had it, so the headers go out in the same order. EARNINGS_JSON's two answers keep their named set.
  - *markRoute* (427 lines, its header above it) and *journalRoute* (534: ingest, notes, newest, the journal and its CSV, trends, today, the shift), following nbxRoute and earningsRoute. Asked from two places on purpose: the sync's three by the raw path, ingest a POST, ahead of the GET-only gate; the pages' five by the decoded path after it, so /api/%6Aournal is still the journal and /api/journal/%6Eewest still no door. One call would move a set across the gate or the decode. The sync's three are asked where ingest was; the doors notes and newest used to wait behind (nbx, streets, places, config/backup) match none of their paths.
  - *The path as asked*, worked out once in route() and handed to nbxRoute, streetsRoute, earningsRoute and goldRoute, each of which worked it out again: one `req.url.split('?')[0]` in the file where there were 26.
  - *scannerLine(line)*: startScanner's 392 lines of message handling, out of the process-supervision closure (startScanner 547 → 154 lines). Before the move a scope analysis (eslint-scope) re-checked the reviewer's reading: the stretch read nothing of the closure (lastWords, buffered, bin, args, lines, chunk), only its own `line`. The same analysis held the route() split: the moved stretches read only req, res and the decoded pathname they are now handed, and nothing left in route() read a var hoisted out of them.

route() is 1,179 lines. Moved code is the old text dedented, with only the path's name changed. Replayed against 924be14, at a frozen clock on an invented journal of 1,500 offers over 30 days, each build in turn in one directory: 160 requests (every route family, the marks and every POST door, 404s, 405s, a NUL, bad escapes, encoded paths, HEAD, gzip, a conditional GET, the event stream) and 34 scanner lines (chatter, non-objects, a torn line, one the handler throws on), in full and in lite. Every status, header (Date aside) and body byte the same, the journal each server ended with the same, and both servers' logs the same once stack frames are set aside; /server.js differs, being the file changed. Checks: rpi/test_lint.py 448 → 451 (send() handed the JSON type in sendJson alone; the path worked out once; route()'s POST doors and the journal's sync doors ahead of the gate and its pages after the decode). Not done: route()'s other POST doors (delivered, drop-undo, choose, held-end, held-pickup, settings, crop) are still inline, and lite/lite.js still works the path out for itself.

**An upload joined a journal read begun before the last upload's append, and stored that batch twice with the ingest lock held (the server review's second round, Nov 2026).** Over a slow card (reads 300 ms late), two posts of the same 60 rows one after the other both said `added: 60`; 120 copies on disk. `readJournal(…, {fresh: true})` (`readNext`) waits for the read in flight and goes in the next, which starts before the last one's callers are answered; one stat when nothing changed. Used by ingest, the Gold save, `earningsFile` and the earnings pick and re-read; every other appendLines decides off memory. Checks: rpi/test_server.py `[fresh]` 3, ordered by a preload that holds the journal's reads after their stat and says what the server did: `added: 60`, 120 copies before; 0, 60 after.

**The driving screen's /api/today kept an answer one offer short under a stat newer than its rows (same round).** Its key was a stat taken before a read that could have begun earlier. Kept now only when its rows are `journalCache.rows`, under that cache's size and mtime. Checks: `[today]` 3, the same preload: warm, joined, the same poll after, a fresh `since` said 5, 6, 6, 7; now 5, 6, 7, 7.

**Targets and the Gold card were worked out again on every offers-page load, identical while the journal stood (same round).** 15,000 invented offers: /api/journal?days=30 spent 218 ms of 270-370 in Advice.targets, /api/gold 160 of 130-220 in strategy.analyse. `keptAnswer` (`targetsKept`, `goldKept`, four each) keeps each until readJournal hands back another array, keyed on what it is worked out from: the offers handed in, object by object (so the millisecond `days` floor, `until`, `limit` and `hidden` are in the rows chosen), the orders taken, and the Targets line, worked out per request — a row stamped ahead coming due is the one way the clock reaches either answer, and it moves the line. Tesseract stays outside the key; a null is not kept. Warm medians of eight: 245 → 59 ms and 121 → 8 ms, every answer byte for byte as at 1b1d964. Checks: `[kept]` 7, counting Advice.targets and strategy.analyse through a preload, the last a row six seconds ahead coming due (it fails with the line out of the key). Open's targetsOut note says what is left.

**map.html's Forget lookups was undone by a save already under way, since DELETE /api/places took no lock (same round).** The save's rename restored what the DELETE had just removed: ten of ten runs against a 3,000-place file. Under `fileLock('places')` now. Checks: `[forget]`, the save held at its rename by a preload: Forget answered on its own and the file came back with 3,001; now it queues and the file is empty.

**Two special days added at once kept one, both answering `ok: true` (same round).** Each add started from the list as it stood; the last rename won. Under `fileLock('specialdays')`. Checks: `[specialdays]`, the first add held at its rename: the file kept 2026-07-04 alone; now both days.

**Lite's shut doors opened to any spelling of the path route() read and lite/lite.js did not (same round).** Lite decoded `req.url` up to its `?`; route() asks url.parse's pathname, which drops an absolute-form target's scheme and host and the fragment and turns a backslash into a slash, and the static handler resolves dot segments and a doubled slash. With LITE=1, `curl --request-target http://127.0.0.1:PORT/api/shift` started the shift report's Python; /shift.html, /map.html, /api/placeslink, a fragment, a backslash and a doubled slash got through as well. route() now reads the path through lite/lite.js's `askedPath` and `decodedPath`, and `shutFor` asks the list of the target as sent, its decoded pathname and that resolved as a file (the route() split entry's "lite/lite.js still works the path out for itself"). Checks: rpi/test_lite.py 12, raw targets sent as given (absolute-form for each shut page and report, encoded, fragment, backslash, dot segment, doubled slash) each 404 saying lite, and an absolute-form /api/status still 200; rpi/test_lint.py's checks of route()'s path name the helpers.

**A lite rig still took a snap press, a calibration backup and a Trends question, and its kiosk could strand Chromium on an unreachable page for the shift (review wave 1, Dec 2026).** lite/lite.js's list shut the copy machine's ingest but not its other door, /api/config/backup (sync.py send_config), nor /api/snap and /api/snap/note — though rpi/lite.py drops the full-resolution frame "for a snap lite does not offer". With LITE=1, POST /api/snap answered 200 and wrote a folder under snaps/ beside the journal (takeSnap, its screenshot tool and all, on a Zero 2 W mid-shift, from any phone on the Wi-Fi pressing Snap on live.html), and a posted calibration answered 200 and was kept as config-backup.json. /api/trends was refused only inline in server.js. All three are on the list now ('snaps', 'the journal copy (sync)', 'the Trends tab'), so /api/lite names them; the shelf, /api/snaps, stays readable, and server.js's inline Trends check is left for the round that owns that file. And lite/kiosk.sh, when the server had not answered within WAIT, opened the card's address anyway, onto Chromium's "This site can't be reached", which does not retry; cage's Restart=always cannot help a browser that has not exited, and the car has no keyboard. It now opens lite/waiting.html from the checkout (a file:// address, escaped, with the card's address after the `#`), which says WAITING FOR THE SERVER and how long, asks /api/lite every 3 s with a no-cors fetch, and goes to the card when anything answers; a server that answered in time still gets the card directly. Checks: rpi/test_lite.py 1295 → 1311: the three doors in the shut list, both ways (bodies a full server refuses, so its side writes nothing); a snap press and a real calibration posted to lite each 404 saying lite, with no snaps/ and no config-backup.json left beside the journal (both 200 and both written before); kiosk.sh run with the browser stubbed, against a closed port (the waiting page, where it handed over the bare address before) and a listening one (the address); and the waiting page in Chromium from file://, saying it waits while nothing listens on the port, then landing on /lite/lite.html by itself once a lite server is started there.
**A pair row held back for the on-time hint read the car again when it was finally written, so a ✓ Took inside the wait weighed the offer against itself (the codebase review, Dec 2026).** recordPairing took `held` at the card's arrival, then waited up to ONTIME_WAIT_MS (4 s) for the NucBox's router; writePairing then asked pairedWith, heldOrders, carryingTwo and sameStoreOf of the live car. A Took on the same card in that window had put it in the car: with carrying two on as a second order, and with it off an Uber add-on joined the trip, which makes carryingTwo true. Reproduced through the server with a router that takes the connection and never answers: the row said heldCount 2, `stack.over` 2, heldAlso the offer itself, and a range that counted the offer's money and minutes twice, on the taken pairs the offers page grades, in a file that is append-only. The car is now taken at `now`, before any wait (`car`: the orders weighed against, every order, whether carrying two was in force, the shared store), and handed to writePairing, so only the hint arrives late; the offer's own id is struck from the lists as sameStoreOf always struck it. Checks: rpi/test_server.py `[pair row]` 2 (carrying two on, and an add-on with it off; each a Took 0.3 s into a 2.5 s wait), both failing before.

**takenRuns read a Drop taken back by ↶ Undo, and the offers page's ✓ taken back on an order in the car, as orders delivered (same review).** It walked every drop row with a Took. orderRecords and the shift report (tools/shift_report.py's `_undone` and its final-mark rule) leave both out; this did not. An undone Drop pressed 90 s after the Took on a $15, 30-minute card became a 1.5-minute run, $600/hr real at 0.05 of its card, and the GPS end later a second run for the same order; a mistaken offers-page ✓ and its untick 20 s later, a 0.3-minute "order". Each reached journal.html's real/card and real $/hr medians over a few dozen timed orders, cardVsReal's notAtDoor and the Gold card's orders taken (goldOrders). Now left out: a drop row an undo row names (its id and dropAt, orderRecords' key), `by: 'offers'`, and any order whose newest word on `accepted` is not a tick, read off the mark rows themselves (by `at`, as the fold reads them), since an offer nobody marked and one whose ✓ was withdrawn fold to the same row. Checks: rpi/test_server.py `[taken]` 2 (Drop, Undo, a GPS end: one run of 34 min; an offers-page take-back: none; a ✓ withdrawn after the order left: none; cardVsReal n 2, notAtDoor 0), failing before with five runs, tku1 twice, and notAtDoor 3.

**Card against real kept orders carried together in its ratio on the claim that "its clock is still its own", which was wrong: an order taken with another in the car is timed across the other's delivery too (same review; the per-mile entry's Open note on carried orders).** doorRuns timed each order Took to its own put-down and cardVsReal pooled them, so the stretch two orders shared was counted once for each. Worked by hand from the same rule in tools/strategy.js: four invented pairs of 20-minute $15 cards on 30-minute clocks, the second taken 10 minutes after the first, read 1.5x and $30/hr where each pair's 40 minutes against 40 card minutes is 1.0x and $45/hr. A first cut marked only orders whose drop row says `carried` 2 or more, and the review of it caught that putDown writes that only on the order put down while the other is still in the car: of A taken, B ten minutes later, A down, B down, only A's row says 2, and B, the order whose clock ran across A's delivery, read as alone, so the four Bs still read 1.5x. Now takenRuns marks each order `together` as tools/shift_report.py's `_alongside` does, both of a pair: `carried` 2 or more, its record's `with` naming another (a partner taken before the window), or a Took-to-end that overlaps another order's, not counting an expiry (its end is a bound) or a card put down by its own re-offer (the same job). Those are left out of cardVsReal's ratios and minutes over, realByPerMile's rates and so refigured's ratio, and counted beside (`together` on both, realByPerMile's only over orders with a $/mi as its `n` is); the comment is corrected, and the offers page says they are left out and why. On the per-mile fixture Uber's measured orders go from 5 to 4, so refigured no longer re-figures Uber (it needs REFIGURED_MIN_RUNS); that fixture's thirteen runs a minute apart, and the finish and taken fixtures' overlapping ones, now each take a day of their own, since overlapping clocks are a car of several. The strategy and shift-report halves are their own packages. Checks: rpi/test_server.py `[card vs real]` (the four pairs written as putDown writes them, the second with no `carried`, one order by `with`, five alone, an expiry and a re-offer overlapping two of the five: ratio 1.2, together 9; the realistic rows read n 10 and together 4 with only `carried` read, at 1.5 over all 14 before either), `[real by $/mi]` (together 9, and 7 of 8 when one card has no miles) and `[refigured]` moved to the measured-alone figures; rpi/test_offerspage.py's `[card vs real]` lead check reworded.

**POST /api/places assigned every key it was sent, so the last browser to open the map overwrote the geocode answers already stored, against the Settled "first answer stands" (same review).** The merge ran `held[k] = v` for keys already held and wrote whenever one key was new, and map.html sends its whole local cache on its first write after opening (onServer is {} until loadPlaces answers). A phone's null for a street the laptop had placed took that pin off every browser until Forget lookups. A key already held is now left as it is; the one exception is a coordinate over a stored null, since "asked, nothing there" is no rival answer, never the other way. The reply adds `filled`. Checks: rpi/test_server.py `[places]` 2 (a batch carrying two held keys at other values and one new: added 1, the held answers unchanged; a coordinate alone over a null: filled 1, written), the first failing before.

**One job re-sent at a new pay and ticked twice read on the driving screen as two jobs taken, both payouts in its earnings (same review).** When Assemble.reOffer matches (both ends read and the same, the same miles and card minutes, a new pay, inside HELD_CARD_MS of the Took), the second Took replaces the first order with a drop row `by: 'replaced'`, and nothing withdrew the first card's ✓, so the fold kept both taken and shiftSummary added both into `earned`: a $12.40 card re-sent at $13.15 read took 2. The replaced row now says `reoffer: true` and `for` the card that took its place, in both modes (with carrying two off a replaced trip is still counted with the next, which is right for one that ended without a Drop); the fold gives the first card `supersededBy`, reading those rows at any age as it reads marks; shiftSummary counts the newest card of a chain only, and only while that card is still taken. No mark is written for the first card: the driver's ✓ stands. journal.html's netTotal, the strategy mix and the Gold count still count both, and can read `supersededBy` when their own packages take it up. Checks: rpi/test_server.py `[re-offer]` 4 (carrying two on: the row, the first card's mark untouched, took 1 at $13.15 less its cost; both still taken on the offers page with supersededBy; the second's ✓ withdrawn, the first counted again; carrying two off: only the re-offer's row tagged, took 2), failing before at took 2.

**Uploading the earnings screenshots at the end of a shift stopped at the 61st picture and gave up on one dropped connection (the owner, Dec 2026: "any improvements or fixes to apply in that area to make it easy and simple to upload screen shots?").** Three things in the way, each measured on the suites' invented pictures. (1) server.js's /api/earnings/shot refused with 429 once EARNINGS_SHOTS_MAX (60) pictures were kept, until the driver found "Delete the screenshots" below the day list; at about a dozen screenshots a night that is a refusal in the second week for anyone who never pressed it. A picture already read is only its pixels by then (its rows and its `.ocr` stay, as that button leaves them), so the oldest read pictures are now deleted to make room, and the refusal is kept only for a folder of unread pictures (no tesseract), whose words now say to install it and press Read again. (2) journal.html's uploadEarnings sent each picture once: one "could not reach the server" (the phone moving between Wi-Fi and data in a car park) left that picture unsent, said only in the end line. It is sent once more after 3 s; a picture sent twice files its trips once (the server's rule), and an answer the server gave is not retried. Its progress line now says to keep the page open, because the pictures go from the page one at a time and a locked phone stops the rest. (3) Close the shift, the other end-of-night step, ends with a link to the Money tab, which opens on the upload box. Checks: rpi/test_server.py's no-tesseract block, cap 2, the refusal's new words, and an upload past the cap with the oldest picture read: 200, that picture gone, its `.ocr` and the unread one kept; it failed on the code before.

### The tools

**No report said what a stack the driver took actually paid: section 2 left every order carried with another out, and the offers page's Second jobs tally grades only the panel's word against the tick (the codebase review's income-stack-outcomes, Dec 2026, report-only).** The journal had what it needed (each order's Took, its end at the door, its card) and nothing joined them, so the most frequent decision on the record (45% of accepted jobs had another card within 5 minutes, AUDITS.md) had no outcome anywhere. `tools/strategy.js` section 9, `stacksOf`: orders whose holds (holdOf, Took to end, the card's minutes for an order with none) overlap are one stack, chained, so A with B and B with C is one stack of three; a trip accepted on the phone (uberHolds) holds the car too, and a Took taken back makes no stack. Its $/hr is the members' card pay less the running cost the rig took off, over one clock from the first Took to the last order's end, section 2's actual $/hr on the stack's own clock. Every member must be timed at the door by the rig (not Uber's minutes), believable (not stepped, not past HOLD_MAX_MIN, not under TOO_SOON of its card) and on a card the rig stands behind (Advice.trustworthy); one member short leaves the stack out, counted as not timed at the door, a doubted pay, or a clock that is no timing. The app's paid figure is not read here, so a guessed amount cannot reach it. Singles are orders with nothing else in the car at any moment, not marked carried with another, not an add-on, by the same checks, compared only in the three-hour blocks the stacks began in. Median and quartiles from five stacks on two shift days (the review's floor), else the n and "too few to give a figure yet". Beside it, the share of offers that came with an order already in the car, the add-ons among them, and how many of those were taken. Off in `light` (the offers page's /api/gold). `tools/report/tables.js` `strategyOrders` now keeps takenRuns' own `together` (the drop row's carried 2 or the order record's `with`) beside its overlap: an order whose partner's Took fell before the window overlapped nothing there and was timed as carried alone. **Measured on invented evenings:** five stacks (one of three orders, 15 minutes of its clocks shared) at $36, $27, $36, $42, $40: median $36.00 (half between $36.00 and $40.00) on four days, against six singles in 6–9pm and 9pm–12 at median $23.00 (half between $20.50 and $24.00), the 4pm single out of the comparison. Timed one by one, the first pair would have read $30 and $20.57. An undone Drop, never put down again, leaves its order no end; it holds the car for its card's 25 minutes, so its partner is no single and the pair is counted not timed at the door (believed, the Drop's 19:05 would have made the partner a single). A stack whose second card read $1.68 suspect is left out, where it would have read $25.02/hr. Descriptive: no verdict, line, target or panel reads it, no pace re-times anything (Settled), no $/mile, and it never says which to do. Both reports print it through `lines()`. Open: the shift report marks `together` only where both ends were measured (`_alongside`), so an order beside one with no end can still sit in section 2 as carried alone; section 9 finds the overlap itself. Checks: tests/strategy.test.js 196 -> 218 (the `with` case fails without the tables.js change; every section-9 case without strategy.js's), tests/placesreport.test.js 529, tests/reportcheck.test.js 24 and tools/test_shift_report.py 343 unchanged.

**Excel ran card text in the places report's 43 CSVs (the tools review, Nov 2026).** `tools/report/csv.js` `csvCell` wrote a pickup such as "=HYPERLINK(...)" raw. It now takes trends.js `safeCell` (an apostrophe before `= + - @`, tab or CR, a plain number spared), quotes `\r`, and `tools/report/io.js` `writeCsv` puts the BOM on every file. Checks: tests/placesreport.test.js 520 → 522.

**`shift_report --csv` wrote the places and notes raw where journal.html's records CSV defused them (the tools review).** `tools/shift_report.py` `to_records_csv` now passes every cell through `safe_cell`, safeCell's rule. Checks: tools/test_shift_report.py 286 → 288.

**Restaurant waits printed a rider's street and a corner as stores (the tools review).** `store_name` and server.js `storeNameSaid` refused only `' & '`: DoorDash's "Wren Hollow Cir NW &, Faketown" and an UberX pickup, "Jamboreeton Blvd, Faketown", passed. Both refuse any `&` and a part before the comma ending on offer_parser's `STREET_SUFFIX` (a quadrant allowed; assemble.js exports its same copy). Cost: "Market Square" and "Ash&Oak Grill" go unnamed; "Gateway Center" keeps its name, Center not on the list. Checks: tools/test_shift_report.py 288 → 291, server.js's copy run in node.

**Two UTC dates headed the places report (the tools review).** `tools/report/render.js` printed its range by `toISOString`, a day past the tabs after 8pm. Both ends are advice.js `dayKeyOf` now. Checks: tests/placesreport.test.js 522 → 523.

**report_check's median gap was the lower middle value (the tools review).** Two gaps of 5 and 10 min said 5. `tools/report_check.js` uses advice.js `median`. Checks: tests/reportcheck.test.js 22 (the pairs check wants 7.5).

**The records CSV dated an order a day out at each clock change (the tools review).** `tools/shift_report.py` took 4 h of real time off, not of clock time as advice.js `dayKeyOf` does: 03:30 EST on 1 Nov 2026 came out 1 Nov, 04:30 EDT on 8 Mar 7 Mar. `driver_day` now. Checks: tools/test_shift_report.py 291 → 292, against `dayKeyOf`.

**gpslog_tidy judged the log gpspipe holds open by mtime alone (the tools review).** After a reboot the clock runs from fake-hwclock's saved minute, so the open log could look older than the last one and be gzipped. `tools/gpslog_tidy.py` also skips the greatest GPS-time name (`GPS_NAMED`, tools/gpslog_name.py's shape). Checks: tools/test_gpslog_tidy.py 52 → 54.

**A checkout path with a space broke both installers in this lane (the tools review).** `tools/install-sync.sh`'s ExecStart= and ReadWritePaths=, and `lite/install.sh`'s `KIOSK_CMD` (labwc autostart, desktop Exec=, cage's ExecStart=), split at the space. All quoted now; rpi/install-service.sh is another lane's. Checks: tools/test_installers.py, new, 10, with systemd-analyze verify.

**A GPS log the NucBox held as both `.jsonl` and `.jsonl.gz` was read twice (the tools review).** places_nightly.sh never deletes, so a log copied before the rig gzipped it stays beside the `.gz`. `tools/shift_report.py` `load_fixes`, the places report's reader too, now skips such a `.jsonl` and counts it (`twins`). Checks: tools/test_shift_report.py 292 → 294.

**The test gate could pass with suites unreported (the tools review).** `tools/test.sh` printed in order and stopped at the first suite with no `.done`; the verdict counted only what it printed, so a runner killed with -9 gave "all 1 suites passed" and exit 0 over five stub suites. It now counts the suites scheduled, says one with no result and moves on (`flush all` once every runner has ended), and exits 1 naming any missing. Checks: tools/test_gate.py, new, 5, on stub suites.

**The places report read every GPS log twice, once per question (the tools review).** `tools/report/io.js` `gpsFixes` and `gpsAt` each ran load_fixes. main now keeps one helper open (`gpsLog`), which keeps each log's fixes (`load_log`, split out of `tools/shift_report.py` `load_fixes`) and answers both windows; nothing is cached on disk. On invented logs of 992,105 usable fixes: the two questions 41.2 → 20.7 s, the build 64.3 and 67.7 → 44.6 and 45.8 s; all 43 CSVs byte for byte, index.html but for its stamp. Checks: tests/placesreport.test.js 523 → 524.

**Every change reached the rig and the NucBox only by a hand-typed pull (Nov 2026).** The owner's standing rule (CLAUDE.md, "Hands free") wants a timer over a step to remember, failing safe. `tools/autoupdate.sh` runs from `uberscan-update.timer`, installed by `tools/install-autoupdate.sh rig|nucbox|off`, never caught up at boot (on the rig a boot is a shift starting): on the NucBox at 04:20 plus up to 10 min; on the rig hourly, since a Pi in a car is off at 04:20 nearly every night, inside `UPDATE_HOURS` (default 22-10,14-16, the lunch and dinner rushes left out) and at most once a driver day (`DAILY_CAP`, the next after the 4am clock turn, dayKeyOf's rule); those two clock skips go to the journal only, so the status file keeps the last real outcome. So a rig updates when it has been on, quiet and still for the window — parked running, on a charger — or never, and the hand pull still works. It fetches one branch (`main` by default) and fast-forwards a clean checkout already on it; it skips, saying why, on an order held, an offer, reading or journal offer inside `QUIET_MIN` (90 on the rig: a driver online can wait over an hour between offers), a server up for less than that (its ages do not survive a restart), the car moving, a boot under 30 min, a server not answering (the rig's cautious side; the NucBox is asked only that), tracked changes, a diverged or refused fast-forward, a requirements, `package.json` dependency or `lite/install.sh` package change, a running sync, or the lock — on the NucBox places_nightly.sh's own, opened to append and never touched, with every child started with the descriptor closed so a server the restart leaves running cannot hold it. After the merge it restarts (uberscan.service and lite's kiosk, or the NucBox's `RESTART_CMD`) and wants `/api/status` from a process younger than the restart (`upMs`, new) and, where a scanner ran before, still up after `HEALTH_SETTLE`; otherwise it resets to the exact commit it was at, restarts again, records "rolled back" and refuses that commit until a newer one arrives. One status file, `rpi/update-status.json` (gitignored), which `/api/status` shows as `update` in a few words, display only; `--status` prints it. `VERIFY_SIGNED=1` takes only commits `git verify-commit` passes, off by default. And places_nightly.sh now runs `tools/report_check.js` and `tools/twin_ids.py` before the swap into checks.txt and checks.html beside the report, linked from the report's header (`--checks`); either failing or passing `CHECKS_TIMEOUT` is said on the page and the night still succeeds, and their stderr goes to the log, never the page. Checks: tools/test_autoupdate.py, new, 136, on a bare origin and a clone with a stub server, a stand-in restart and a stated clock (02:30, 03:55, 04:05, 15:10, 03:59 and 04:00 the next morning, the cap and the turn), each rule confirmed by removing it: the dirty, busy, unreachable, lock, rollback, fresh-process, descriptor, diverged, dependency, hours, cap, 4am-turn, server-age and 90-minute checks each fail; systemd-analyze verify on both units; tests/placesreport.test.js 524 → 525 (the header link and `--checks`' names); rpi/test_server.py 1554 → 1555 (a snap's status.json still what /api/status answers, less `upMs`, which is held to have only grown).

**The owner's rig is started by the HTTP Server Manager, not by uberscan.service, and the update could only restart the service (the owner's terminal, 22 Nov 2026: `Unit uberscan.service not found`; the manager runs Start.sh as one of its programs, the NucBox's way too).** `tools/install-autoupdate.sh rig` threw away a `--restart-cmd` and wrote none, so on a manager-run rig every update would have restarted nothing and rolled itself back. It now keeps the command on the rig as on the NucBox, and says so when neither a command nor the service is there. And `/etc/uberscan/autoupdate.env` was written 0644: a restart command that asks the manager's API holds or names its token, so the file is now 0600 and owned by the account the update runs as. Checks: tools/test_autoupdate.py +2 (the rig keeping its command verbatim; the file's mode), both failing on the installer before.

**twin_ids blamed every deadline card's twin on the minutes, which _returning never compared (the codebase review, Dec 2026).** `tools/twin_ids.py`, the measurement the twin fix is to be chosen by, held the second id against the first by each row's `minutes` and `miles`. Those are the verdict's (journal.py `row_for`): on a deadline card `minutes` is the time left until "Deliver by", and `miles` may be a lost decimal rate() recovered. `_returning` compares the card's own figures, parsed — kept on every row as `content[1:3]`, the tuple resume() reads back. An invented "$18.00 … 24 mi … Deliver by 6:25 PM" rated a minute apart wrote row minutes 35 then 34 with content minutes None both times, so the pair counted under `minutes` although _returning had compared None with None and passed: a fix aimed at minutes tolerance would have changed nothing. And believability, which picks the first id's last believable reading and decides `first id never believable` and `bBelievable`, was asked of the verdict's figures too, where consider()'s `impossible` asks OP.doubt of the parsed ones: the same card with the deadline eight then seven minutes off is `speed` at $18.00 over 24 mi by the row, so the pair went under `first id never believable` although the journal had doubted (18, None, 24), found nothing and remembered the card; and a card stating 14 min and 24 mi, impossible to the journal and never remembered, passed on a recovered 2.4. `_figures` now reads `content[1:3]`, falling back to the row's own for a row written before content existed, and believability, the minutes and miles tests, their differences, the no-miles test and `backLater` all take it; a pair with one old row and one new is held by the rows' own figures on both sides, like with like. Still read-only and still counts and differences only. Checks: tools/test_twin_ids.py 35 → 46 (a deadline pair 62 s apart is `identical`, with no minutes difference, and its later reading comes back to the first's figures; with the deadline close it is still `identical` and the second believable; content's minutes still decide `minutes`; a lost decimal recovered on one row is not `miles`; a card impossible by its own figures is `first id never believable`; an old row beside a new one is `identical`), each fix confirmed by removing it: the content figures, the believability and the like-with-like pairing each fail.
**A key turned off in the two minutes after an update's merge left code nobody had checked running on the rig for good, and a driver going online during the fetch had the server restarted under the shift's first card (review, Dec 2026).** `tools/autoupdate.sh` rolled back only inside the run that merged: merge, restart, up to `HEALTH_TIMEOUT` + `HEALTH_SETTLE` (90 + 20 s on the rig) waiting for `/api/status`, then the reset. The rig updates parked with the engine running and the car switched off is its normal shutdown, so the window is real: the next boot ran the new commit with no health check, the status file still said the run before, and a commit that could not serve made every later hourly run record "the server did not answer" while nothing ever reset it. Separately, the shift question was asked once, before a fetch that may take `FETCH_TIMEOUT` (120 s), and not again before the merge and restart. Now the merge is written into the status file as `pending` (from, to, whether a scanner ran, the real clock and the boot id) before it is made — and when that cannot be written, the update is skipped, since without it a power cut is the old blind spot — and `record` carries it through any skip until "updated" or "rolled back" settles it (a refused fast-forward drops it too). The next run, under the lock and before the clock's gates and the boot's (a rig booting for the dinner rush on code that cannot serve is the case it is for), finishes it with the health check's own rules less the restart: an answer within `HEALTH_TIMEOUT` from a process started after the marker (any process, when the boot id has changed since: a Pi has no RTC, so its clock cannot order the two across a reboot), then `HEALTH_SETTLE` later the same process (`upMs` at least that), and, if a scanner ran before the merge, the scanner running and not fallen again during the settle (the lifetime `fell` may hold a hiccup from an hour of shift, so it is compared with the first look, not with 0). Passed: "updated", noted as cut short, no restart. Failed, on a clean checkout on the branch: reset to the exact commit, restarted, "rolled back", the commit refused. An old process still answering (a run killed after its merge, no reboot) is the new code not started: skipped, still pending. A checkout not at the pending commit forgets it and touches nothing — unless the marker was rewritten as `rolling` just before a rollback's reset, which tells a rollback cut after its reset (HEAD back at `from`, refuse the commit) from a run cut before its merge (forget). The restart it makes breaks no working shift: uberscan.service restarts a crashed server forever (`Restart=on-failure`, no start limit), so a commit that listens and dies is caught only by "it restarted itself", and the rollback is of a server or scanner that keeps dying, which reads no card. A first version of this asked for one answer and nothing else, and the review showed it kept both that commit and one that broke only the scanner for good. And just before the merge the rig asks `/api/status` and `/api/journal/newest` again through the same judge; anything but a plain idle is "skipped: a shift began during the fetch", and a server gone quiet in the fetch is a skip as well. Checks: tools/test_autoupdate.py +17, all invented commits: a restart command that kills the script after restarting (bash -c's parent, the power cut) leaves the broken commit checked out and pending, and the next run in the dinner rush (18:40, outside `UPDATE_HOURS`) rolls it back with exit 3 and refuses it; the same cut after a good commit is kept on the next run with no restart; a marker for a commit no longer checked out is forgotten and the run goes on; the lock held keeps the marker, the run after settles it; a refused fast-forward leaves nothing pending; a stub that turns from idle to an offer (and to a 500) between the first look and the second is skipped with nothing moved. Against the script before this, 13 of the 17 fail (and two installer checks after them, whose commit chain moves); dropping the refused fast-forward's clearing fails its check, and asking the recovery after the clock's gates instead of before fails the dinner-rush rollback. Then +22 for the review's round: a stub that answers once and then 500s, one whose manager restarts it every two seconds, and one whose scanner falls, each cut short and rolled back on the next run; a scanner with one old fall, running, kept; a run killed before its restart, the old process answering, skipped and pending until a new process answers; a marker from another boot taking a process "older" than it; a rollback killed at its own restart finished on the next run with the commit refused and not merged again. Without the settle look the three rollbacks fail, comparing `fell` with 0 fails the hiccup, `SINCE` at 0 fails the old process, and without `rolling` the cut rollback is forgotten. 138 → 177.
**The end-of-shift report compared a guessed earnings amount and a doubted card, timed the later order of a stacked pair as a lone one, and never said what the night paid an hour after the miles between orders (the codebase review, Dec 2026).** Four faults in `tools/shift_report.py`, each measured on an invented journal. (1) `card_vs_actual` and `paid_cells` never looked at `amountGuessed`. So an invented "S2210" guessed as $22.10 against a $10.00 card went into compared, the totals, the flag and the widest gaps at +$12.10, though earnings.js compareOf and rangeSummary keep such an amount "shown, never compared". Both now leave it out: the section counts it ("1 amount read without the decimal point, left out"), and the records CSV prints the amount with paid less card blank and a note saying why. journal.html `paidCells`, held to paid_cells word for word, takes the same one-line guard (outside this package's files). (2) `strategy_orders` gave strategy.js only the drop row's `carried`. A pair taken at 18:00 and 18:10 and dropped at 18:30 and 18:40, where neither drop row said two, came out as `together` 0. It now sends `together` when `_alongside` found the overlap with both ends measured, and raises `carried` to 2, which is what strategy.js timedOf reads today; the pair now counts as together 2. Leaving such orders out of the ratio is strategy.js's half, in another package. (3) `_order` used the reading at the Took with no trust check, so a suspect reading of $136 over 10 min went into rates(), the summary's medians and card against actual. `untrusted_why` reads the row's own `suspect` and `doubt` (or, where the offer rows are gone, the order record's card or its `doubt:` flag). Such an order keeps its timing and its place in its app's n, has no $/hr, is left out of the ratio, the waits' cost and the comparison, and is counted and named. server.js withPay (the Boost+ re-read) is not ported, because a second copy of a pay rule is what CLAUDE.md forbids, and since the label stretch it reaches only old rows. (4) Every net in the project takes the cost off the card's miles alone, and the shift report and shift.html had no figure for the night at all. `shift_figures` now gives one block at the top of the text, `night` in the --json, and a first section on shift.html. It shows: the cards' pay (untrusted, canceled and unread cards left out and counted); what the app paid beside it (a guess left out); hours on shift, rig on to rig off by the GPS log with gaps out, and labelled so; gross $/hr; GPS miles and the share driven with no order held (`held_figures`, totals()' own rule over the union of the holds); net $/hr after the rig's own `costPerMile`, from the day's offer rows, on every GPS mile (miles in gaps not counted, and it says so); and the time spent with no order, at stores and otherwise with an order. Orders taken outside the log's span are counted and the $/hr is said to read high, since their pay is in and their time is not. With no log there are no hours and no net, and it says why. It is descriptive only and reaches no verdict, line or rule; the module docstring's cost paragraph now names the one place a cost meets miles. Checks: tools/test_shift_report.py 296 → 336, each new check failing on the code before it: [card vs actual] and [paid] the guess; [together] the overlap-only pair through strategy.js; [untrusted] the suspect reading; [night] the invented two-order shift worked by hand ($25.00 over 1 h 40 min is $15.00/hr; 26.1 mi, 43% with no order; $10.30/hr net at $0.30; 50/10/40 min), plus no log, no cost, the evening whose log ends early, the JSON and shift.html. rpi/test_server.py's /api/shift key list gains `night` (another package's file, one line). shift.html was rendered with a full block at 390 and 360 wide with no sideways scroll. Open: strategy.js still reads together off `carried`; rpi/test_dashboard.py's shift-page fixture has no `night`, so its layout floors do not see the block; and the per-night CSV across nights is not built.

**A second look at that shift-report round found the doubted card still timed at about $690/hr by strategy.js, still printed as a -122.40 gap in the records CSV, and the night's gross silent on the orders it would not time (the package's adversarial review, Dec 2026).** Measured on the same invented 19th: V1's $136 suspect reading over 11.8 min went to strategy.js through `strategy_orders` with its actual minutes, since that function asked `reliable` and never `untrusted`, so timedOf rated it and it sat in the pooled actual/card ratio, r(T), byRate and paidLines, while the report's own table said it was in no $/hr. It now goes with no actual minutes or miles, so strategy.js counts it unmeasured and its hold stays for section 6 and the overlap; not pay=None alone, which timedOf would fill from the offer row. `paid_cells` leaves paid less card blank for such an order, as it does for a guess (journal.html paidCells has no trust field to ask, so the blank is the report's alone, and its docstring says so). `shift_figures` keeps the pay of an order it would not time (replaced, expired, no end, put down too soon, never driven) in the gross, because most of them were driven, but counts them as `unreliable`, and the text and shift.html say how many and that one put down 113 s after its Took beside another may never have been delivered. Net $/hr below nothing prints as -$3.20, not $-3.20, in both the text (`_usd`) and shift.html. Checks: tools/test_shift_report.py 336 → 343: [untrusted] strategy_orders and strategy.js's unmeasured count over the V journal, and paid_cells' blank; [night] the unreliable count and its words, the signed net, a hair under nothing as $0.00; each failed on the code before it. rpi/test_dashboard.py's shift-page fixture gains a `night` filled to its longest lines with a negative net, so its no-sideways-scroll and 12px floors at 390 and 360 now see the block (another package's test file, one fixture and one check).
