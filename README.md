# Uber Scan

A one-screen calculator for ride offers. Type the pay and the time, get **$/hour**
before the offer times out.

Built as an installable web app (PWA): it goes on your home screen like a normal
app, opens instantly, and works with no signal.

## Using it

Three numbers, one thumb:

1. Type the **pay** — the app starts on that field.
2. Tap **NEXT**, type the **minutes**.
3. Tap **NEXT**, type the **miles** (optional — only affects $/mile and cost).

The big number and the color update on every keystroke, so you usually know the
answer before you finish typing:

| Color | Verdict | Meaning |
|---|---|---|
| 🟢 | ACCEPT | at or above your target $/hr |
| 🟠 | CLOSE CALL | within the near-miss band below target |
| 🔴 | PASS | below the band |

A fourth answer, on this keypad as well as on `scan.html` and `live.html`: where
the figures cannot be trusted as a rate, no number is shown at all — the
headline, $/mile, $/min and net pay all read `--` — and the verdict names the
figure to fix instead. Here that is the figure you just typed: **CHECK THE PAY**
(a payout no offer makes), **CHECK THE TIME** (a duration no offer states),
**CHECK THE DISTANCE** (more miles than those minutes can drive) or **CHECK PAY
AND TIME** (the two together are a rate no offer pays — $11.84 typed as $118.40
over 20 minutes is $355/hr). The two camera screens can say two more that
typing cannot: **CHECK THE TIME** on a card whose second leg the camera could
not time, and **NOT AN OFFER** on a screen that is not an offer at all — a
route planner or an idle screen with a payout on it — where there is no figure
to check.

Other keys: **⌫** deletes (and on an empty field jumps back to the previous one),
**CLR** resets, **LOG** saves the offer to history — except an entry showing one
of those four, which it refuses and tells you which figure to fix first.

If haptics are on, each key gives a short buzz and the verdict gives a distinct
one — a double-tap buzz for green, a long buzz for red — so you can feel the
answer without staring at the screen.

## When Uber takes the screen

Uber's offer card is a *system overlay* — it uses the "Display over other apps"
permission, so it can appear on top of whatever you are doing, including this app.
Three things help, in order of how well they work:

**1. Split screen (best, nothing to install).** Open Uber Driver, then Recent Apps,
tap the Uber icon at the top of its card, choose *Split screen*, and pick Uber Scan
for the other half. Put Uber on top and the calculator underneath. Both are live at
once, so you read the offer and type without either app going away. Worth setting up
once at the start of a shift.

**2. Nothing you type is lost.** Every keystroke is saved immediately. If Uber does
take the screen mid-entry, reopening Uber Scan brings your digits back exactly where
they were, with the same field selected. Drafts older than 3 minutes are dropped, so
you never come back to a stale offer's numbers.

**3. Turning off Uber's overlay permission** (Settings → Apps → Uber Driver →
Display over other apps) stops it from covering other apps entirely — but drivers
report Uber demanding that permission before it will let you go online, so this one
may cost you more than it gains. Try split screen first.

## Targets (⚙︎)

| Setting | What it does |
|---|---|
| Target $/hour | The green line. Default $25 — but see **where to draw the line** on the offers page, which works out from your own offers what that line is costing you. |
| Near-miss band | How far below target still counts as amber. Default 15%. |
| Cost per mile | Gas and wear, subtracted from the offer before the rate is figured. Set it to `0` to see gross pay; the 2025 IRS rate is `0.70`. Served by the rig, this is the rig's figure too: the box shows what the rig is costing a mile at, a change is sent to it when you leave the box, and the line under the box says whether it took. |
| Pickup padding | Minutes added to every offer, since the quoted time usually ignores the drive to the rider. |
| Haptics | Buzz on each key. |

There is no account and no tracking. History is kept in the browser. The
settings are too, and change this keypad, not the rig's panel — except cost
per mile, which, served by the rig, is the rig's own figure as described above.
The one thing it talks to is the rig: served by the rig's own server,
**LOG** also hands the offer to the rig's journal so the offers page can count
it, and says so in the history when that did not get through. Served from
anywhere else (GitHub Pages, a file), it asks once whether a rig is there,
hears nothing, and keeps the offer on the phone until one answers.

The phone holds the most recent 1,000 of those — about six days of heavy
scanning with no rig ever reachable, and roughly a third of what a browser
gives one site. Past that the oldest come off, and the scanner's status line
says how many and back to when. It says so too when the browser will not store
a row at all, which is a setting rather than a full disk and happens on the
first offer rather than the thousandth.

## The math

```
minutes = entered minutes + pickup padding
net     = pay - (miles x cost per mile)

$/hour  = net / (minutes / 60)
$/min   = net / minutes
$/mile  = net / miles
```

The driving panel and the lite card are the exception, and deliberately:
their `raw $/hr` and `$/mi` are `pay / (minutes / 60)` and `pay / miles`,
nothing taken off, because they sit in a row whose job is to match the card
on the phone, beside the boxes that divide to them. The line under the
headline shows the car's cost, so nothing is hidden by it. Both show `--`
where the minutes or a trusted distance are missing, or the verdict was
withheld (card-words.js); neither feeds the verdict.

## Installing on a phone

The app needs to be served over HTTPS to install. The quickest route is GitHub
Pages:

1. In this repo: **Settings → Pages**.
2. Under **Source**, pick **Deploy from a branch**, choose this branch and the
   `/ (root)` folder, then **Save**.
3. Wait a minute, then open `https://<your-username>.github.io/Uber_Scan/` on your
   phone.

Then add it to your home screen:

- **iPhone (Safari):** Share button → *Add to Home Screen*. Must be Safari;
  Chrome on iOS cannot install it.
- **Android (Chrome):** the *Install app* prompt, or ⋮ → *Add to Home screen*.

Launched from the home screen it runs full screen with no browser chrome, and it
works in a parking garage with no bars.

## Running it on a server

```sh
npm start          # or: node server.js
```

Then open `http://localhost:8080`. `PORT=3000 npm start` to move it. There are
no dependencies to install — `server.js` is plain Node with a zero-install
static file server, and it is what `package.json` points `main` and `start` at.

The home-screen install needs HTTPS, because browsers gate service workers
behind a secure context. From the project directory:

```sh
npm run cert       # writes ./ssl, then restart the server
```

The certificate is found on disk rather than configured, so this works even when
a process manager is the one running `npm start` and there is no shell to set an
environment variable in. https then serves on 8443 *alongside* http on 8080 —
nothing pointing at the old address breaks — and startup prints the URL to open
on the phone.

Accepting the browser's warning is enough for the camera but **not** for the
offline install; for that, install `ssl/ca.pem` on the phone.
[SCANNING.md](SCANNING.md) has the details and the per-platform steps.

On a Raspberry Pi with a camera, `npm start` also runs the rig's autopilot —
which aims, calibrates and then reads offers — wherever `rpi/autopilot.py`
exists, serving the live verdict at `/live.html` and its state at
`/api/status`. **On your phone over the VPN, `http://<rig>:8080/live.html?route`**
(⤳ Route on the keypad and the offers page) is that screen's Map view alone and
read-only: the order in the car along the road, the live car dot, and the offer
on the panel in teal with its pay, minutes, miles and the pair line above the
map, so you can see while waiting at a restaurant whether a new order fits along
the route. It writes nothing; mark offers on the offers page. **Beside its
▤ Offers, ◷ Shift opens `http://<rig>:8080/shift.html`**, today's shift so far
as the end-of-shift report has it (also linked near the top of the offers
page): the totals (rig on and off, left and back at start, miles, minutes
moving and stopped, the stops and gaps), each order's card against what it
really took and how it ended, and the Pinning section — read-only, upright on
the phone, no address and no coordinate, off `GET /api/shift` (which runs
`tools/shift_report.py --json`, kept 30 s). And a **Drop** pressed by mistake
can be taken back: for ten seconds the same button reads **↶ Undo** (on the
offers page, the In car line's Drop does the same), and a press puts the order
back exactly as it was. See
[rpi/README.md](rpi/README.md). On any other machine, the
copy at home included, set `SCANNER=0` so it does not try.

**If your host tried to run `ui.js` (or the old `app.js`) with Node and died on
`ReferenceError: document is not defined`**, that is the symptom of this project
being executed rather than served. Everything in it except `server.js` is
browser code, and Node has no `document`. Point the host at `server.js`, or let
it read `package.json`, and it will serve instead.

## The NucBox at home: a map search, a road router and a street index

The NucBox that keeps the copy of the journal also runs the map services the
driving panel's **Map view** can use instead of the public ones: its own
Nominatim (place search) and its own OSRM (road routing), both built from the
Georgia extract of OpenStreetMap, and a **street index** made from the same
file and answered by the NucBox's own `server.js` (where two streets meet, and
the stretch of one). The rig reaches them over Tailscale; the browser never
does — `server.js` relays a few narrow questions to them and nothing else.

### What was run on the NucBox

OSRM, car profile, multi-level Dijkstra, port 5000, from the directory holding
the Georgia `.osm.pbf` (Geofabrik names it `georgia-latest.osm.pbf`; use the
name of the file you have):

```sh
docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-extract -p /opt/car.lua /data/georgia-latest.osm.pbf
docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-partition /data/georgia-latest.osrm
docker run -t -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-customize /data/georgia-latest.osrm
docker run -t -i -p 5000:5000 -v "${PWD}:/data" ghcr.io/project-osrm/osrm-backend osrm-routed --algorithm mld /data/georgia-latest.osrm
```

Nominatim 4.5, image `mediagis/nominatim:4.5`, `PBF_PATH` pointing at the
extract, `THREADS=4`, its database in the named volume `nominatim-data`,
served on port 8088. It gets **its own copy of the `.pbf` in `~/nominatim`**,
because the image chowns what is mounted at `/nominatim` and doing that to the
directory OSRM reads from is a surprise nobody wants. `--shm-size=1g` is in the
command the driver ran, as in the image README's examples: PostgreSQL inside
the container works in shared memory, and Docker gives a container 64 MB of
it unless told otherwise. The container-side paths below are the image's own README's for 4.5,
not something this repo measured:

```sh
mkdir -p ~/nominatim && cp georgia-latest.osm.pbf ~/nominatim/
docker run -it --shm-size=1g -e PBF_PATH=/nominatim/data/georgia-latest.osm.pbf -e THREADS=4 \
  -v nominatim-data:/var/lib/postgresql/16/main -v ~/nominatim:/nominatim/data \
  -p 8088:8080 --name nominatim mediagis/nominatim:4.5
```

**TIGER (US house numbers) was not imported.** The setting name that turns it
on for this image was not found, and the import ran without it. House numbers
in Vosk County are there anyway, from OSM itself (below); elsewhere a street
may have none.

### What the real install answered

Measured against the driver's NucBox, over its Tailscale address (written
`100.x.y.z` here and below — use your own):

| Asked | Answered |
|---|---|
| route Harrowen Square (-44.5499,33.9526) → Nine Rivers (-44.3880,33.7490) | 31307.4 m (19.5 road mi); OSRM's 1659.8 s is free-flow and is never used |
| `q=McDonald's`, `viewbox=-44.65,34.04,-44.45,33.87`, `bounded=1`, `limit=10` | 10 branches, all inside the box, each with a house number and street ("McDonald's, 2700, Gusty Hill Road Southeast, Hollowmere, Harrowen, Vosk County, 90667") |
| `q=Gloamwood Pkwy SE, Solvane, GA` | nothing |
| `street=Gloamwood Parkway Southeast` in a bounded box, no town | 2, in Hollowmere, Vosk County |
| `street=1985 Vosk Parkway` in a bounded box | 3, at "1985, Vosk Parkway, Tellmoor" |
| `q=Dave's Hot Chicken` | nothing — it is not in OSM |
| Vosk Parkway NW | one point for the whole street |

So: Uber's abbreviations (Pkwy, SE) are fine, and Uber's **town is the postal
town**, which often is not OSM's (Solvane against Hollowmere; Harrowen against
Tellmoor for 1985 Vosk Parkway). A place is therefore searched **inside an
area and never by its town**, and the town is not used to choose among what
comes back either: as a tie-break it pinned a namesake 1.35 mi from the right
street because its OSM address said the card's postal town. And because a
street comes back as one point, "the stretch of a street inside the circle"
and cross streets ("A & B, Town") are not answerable this way — they are the
street index's (below). Without it the panel says "no pin for … — no street
index to ask" rather than pinning one of the two.

### The street index

Uber prints most dropoffs as a corner — 403 of the week's 1,166, 390 different
ones ("Foothill Trl & Farrowdene Dr, Harrowen") — to keep the customer's
address off the card. Where two streets meet is a question about the street
graph, which is in the Georgia file, so it is answered from that: once, on the
NucBox, `tools/street_index.py` keeps every **named** way a car is driven on
(motorway down to residential and living_street, the `_link`s, and named
`service` drives — an apartment complex's or a shopping centre's own drive,
where dropoffs often are; never a footway, path, track or building) inside the
box `--bbox=W,S,E,N` names, in degrees: the driver's own metro, every town the
cards name with a margin, since a card's disc reaches its own distance past
where the car was. The box is the driver's to give and is written nowhere in
this repository. It writes one JSON file. `osmium-tool` cuts the file (apt,
1.16.0 on Ubuntu 24.04); the rest is Python's standard library. Run from the
repo on the NucBox:

```sh
sudo apt install osmium-tool
python3 tools/street_index.py ~/osrm/georgia-latest.osm.pbf ~/streets.json --bbox=W,S,E,N   # the "=" matters: a western W starts with "-"
```

It prints what it kept and dropped, how long osmium and the index took, and
the file's size. Then the NucBox's own server loads it at start:

```sh
NUCBOX_STREETS_FILE=~/streets.json npm start      # on the NucBox
```

(under systemd, an `Environment=NUCBOX_STREETS_FILE=` line with the full
path — systemd does not expand `~`) and prints "Street index: N names, W
ways, M nodes from …, loaded in X ms,
heap Y MB" — the real figures, which nobody has yet read off the NucBox.
`curl localhost:8080/api/streets` says the same. A file that is set and cannot
be read is said at start and on every question, never as "no such street".

What it answers, `GET /api/streets/cross?a=&b=&box=`,
`/api/streets/stretch?name=&box=`, `/api/streets/named?name=&box=`,
`/api/streets/whole?name=&box=` and `/api/streets/tail?name=&box=` (box
`left,top,right,bottom`, optional but for `named`, `whole` and `tail`):

* **Where two streets meet** — ways that share a node meet there, and ways
  that cross without one (a bridge) where their segments cross. Points within
  100 m of each other are one meeting, so a road across a dual carriageway is
  one corner, not two, and each meeting says how far its points spread: two
  names carried by one road meet along all of it.
* **A street's stretch** — the polylines of its ways inside the box, cut at
  the box's edge, at most 8000 points (or none, said as cut).
* **Names** are matched in four steps, the first that finds anything winning:
  exactly, after case, punctuation and the USPS abbreviations both ways
  (Trl/Trail, Pkwy/Parkway, NW/Northwest …); with a directional on one side
  only (two names each with one the other lacks never match, wherever they
  stand — in Solvane NW and SE are different streets, and "Main St NW" is not
  "S Main St"; one on one side only is the rule's own risk: 18 of its 112
  pairs on the week's card names put a leading N, S, E or W against none, West
  Tallett Pkwy against Tallett Pkwy, which can be another street, and only
  the disc then tells them apart); the same after dropping the OCR's litter — one- and two-letter
  tokens after the street's type printed short ("Ct re ou NW"), never a word
  before the type, which is the name ("Ol Belvan Rd" is not Belvan Road), and
  never a digit; and with one letter misread in one word — only i for l
  or l for i ("Tri" for Trl, "PI" for Pl, "Biue" for Blue), which is 177 of
  the 190 one-letter-for-another differences between two frames of one card
  on the week's address lines, while any letter for any letter matched Beach
  St (Ivyhame) to Beech St (Harrowen), both on the cards; never in a word under
  four letters unless it is a street word; only among the names inside the
  card's disc; and only when no rule before it found the name anywhere. So
  12th St NW and 17th St NW, and Parliament Ct and Parliament St, all on the
  cards, stay apart. A type the reader misreads the same way in every frame
  is refused: "Cedar Ridge Or" (for Dr) is on the cards and finds nothing.
  Each of the week's 722 cross-street
  halves, asked of an index holding every other half, matched another in 29
  cases: 28 the same street by reading, and bare "Plumleigh St", which
  matched both Plumleigh St NE and Plumleigh St SW — two streets, and where
  each meets the other name is what decides between them. The card's town is
  never sent and never used.
* **The one street a name as read is** (`named`, asked only inside a card's
  box) — for a held order's door the NucBox's search found nothing for: the
  names above, counted among the streets inside the box, and then a read that
  lost the street's type and cut its last word short ("…r" for "…ns Ln", at
  least four letters before the cut read right). A street only when exactly
  one inside the box fits; two are none. The rig asks it (relayed as
  `/api/nbx/named`) and then the door by that street's own name. **The
  NucBox's copy of server.js answers this, so the NucBox needs a `git pull`
  and a restart before the rig can ask it.**
* **Every street of a name reaching into the box, whole** (`whole`, asked
  only inside a card's box) — each street's ways joined where they share a
  node, its whole length in metres (not cut at the box), and its polylines up
  to 2 km. The rig asks it when a held order's door is a house the NucBox's
  search does not hold on a street it does ('no house number') and no place
  was found: exactly one such street touching the card's disc, 600 m long at
  most, arms the GPS drop on the street ("● armed by street"). **The NucBox
  needs a `git pull` and a restart before the rig can ask this one too.**
* **The streets a store's door printed short can be** (`tail`, asked only
  inside a card's box, and only for a PICKUP with its store's name) — the
  names above counted inside the box, else the streets there whose name ENDS
  with the printed words at a word boundary ("Wrenley Pkwy" ends "Ossian W
  Wrenley Pkwy NW"; a quadrant printed must agree; the printed words must end
  in a street type with a name word before it), with their polylines in the
  box. The rig asks it when a store's door was not pinned (the owner's snap of
  2 Nov: DoorDash printed "<n> <B> Pkwy" under the store, OSM's road is
  "<A> W <B> Parkway Northwest"): the door again by the one full name, else the store by its
  name round that street, pinned only when exactly one place of that name
  lies in the card's reach within 200 m of the street. Never for a dropoff.
  Uber's pickup too: its card prints "<Store> (<n> <street>)" on one line,
  and the name before the bracket is the store (the owner's Uber offers of 2
  Nov), the same questions in the same words.
  **A NucBox without it answers 404, and the pickup is refused as before;
  `git pull` and a restart there.**

Measured: the suite's synthetic streets load in 1 ms. The real metro's size
is **not known** here, and every figure that follows is for a synthetic grid
of an **estimated** size — an estimate of about 84,000 named ways and 800,000
nodes (itself from an estimate of roughly 21,000 road miles at a node every
40 m), not a count. A grid that size took the exporter 3.8 s (OPL to index)
at 286 MB, made a 10.5 MB file, and loaded in 0.6 s at a 139 MB heap (243 MB
resident); three times that estimate took 12.4 s at 809 MB, 31.8 MB, and 1.8
s at 401 MB heap (543 MB resident) — all in the container this was written
in, not on the NucBox. The osmium steps on the real 341 MB file were not
measured; the exporter and the server print the real figures when run.

### The restaurant map (on the NucBox)

Where the restaurants are, and the commercial areas they cluster in, drawn on
the map page as the 🍴 Restaurants layer; and the map's sidebar ranks
restaurant chains, and once offers are placed the commercial areas, by what
their pickups paid against the same hours (the owner, Dec 2026: "it would help
me find where those are around me instead of guessing"). Built from the same
OpenStreetMap file and the same box as the street index:

```sh
python3 tools/food_index.py ~/osrm/georgia-latest.osm.pbf ~/food.json --bbox=W,S,E,N
NUCBOX_FOOD_FILE=~/food.json npm start      # on the NucBox
```

(under systemd or the HTTP Server Manager, `NUCBOX_FOOD_FILE` with the full
path). The server prints "Restaurant index: N places from …" at start and
serves it at `/api/food`. The rig sets nothing: with `NUCBOX_STREETS` set it
relays the NucBox's copy at its own `/api/food` (kept six hours, and through
a NucBox that goes away), and the driving panel's map draws it under the
pins — the areas with their counts of places, each restaurant from zoom 15,
never tappable, no control on the bar. A rig with no NucBox draws nothing.
Map view on the panel is remembered across reloads and stays up with no
card (your dot and the areas); until ⛶ Map is pressed in that page, a
card's places are looked up on the NucBox only, never the public map.
On map.html the layer greys the street map under it, marks with a ✓ every
pickup the rig's GPS reached on an order you took, and ties an offer to a
branch when its chain's nearest branch is at least three times as near as
the next, within six miles of the car (names matched past punctuation, "&"
and extra words); the "By restaurant area" ranking reads both without a
lookup. Both maps count, shade and size each area by its places NOT shut now
by their OpenStreetMap opening hours (a place with no hours still counts) —
how many restaurants, never pay — and leave out a badge that would sit on a
bigger one. The panel's map also draws a ✓ where the rig's own orders picked
up (`/api/pickups`, pins only, 120 days), and with no card up, a line over
its foot: the nearest area with 20 or more places open, how far and which
way, and an OpenStreetMap address in it to type into the phone; the area
it names is ringed in yellow with a dashed line from the car, and a tap on
another area names that one instead (a tap off every area, the nearest again).
Once 30 places match a name on your scanned cards (`/api/offered`, no GPS
fix needed; a chain's every branch), both maps count only those — the restaurants
that actually send you work — and a new one joins when a card first names it;
map.html's "Only places on your cards" switches back to every place.
With the router set (`NUCBOX_ROUTER`), the line picks the target by drive
time and leads with it ("↗ 9 min busy area · 31 open · 2.1 mi NE · <address>"),
puts the minutes under the three nearest big areas, and turns amber, "Thin
here", after ten idle minutes over a mile from any big area. With one order in
the car and its dropoff pinned, it says where to go once it is delivered
("After this drop · ↗ 6 min · <address>"); tap an area on the map page for
what it has sent you. map.html's sidebar adds
"Where offers come while you wait": each area's offers an hour, off the gaps
between offers with the car in one place, against the same hours everywhere.
To keep food.json fresh without a step: `sudo bash tools/food-refresh.sh
install --bbox=W,S,E,N` on the NucBox (monthly, as the checkout's owner; keeps
the old file on any failure; `bash tools/food-refresh.sh --status`). Every
server holding the file reads it again within a minute of it changing, so
nothing needs restarting. Hours and
addresses arrived with the index of 19 Dec 2026: an older `food.json` has
neither, so rebuild it with the command above.
It keeps restaurants, fast food, cafes, food courts, ice cream, bars, pubs,
pharmacies, supermarkets, convenience stores, bakeries, delis and liquor
stores (`KINDS` in the tool). Places within 200 m of each other chain into
one area, four or more make one (`food-areas.js`). A count of restaurants is
where work can start, never what it pays: no colour on the layer is a rate,
and the rankings carry the town ranking's test (AUDITS.md, Settled, the heat
map).

### Setting it on the rig

Three settings in the server's environment, beside `PORT` and `JOURNAL`,
empty by default — and **empty is exactly the old behaviour**: the panel asks
the server whether any is set, hears no, and searches the public geocoder at
one a second as it always has.

```sh
NUCBOX_SEARCH=http://100.x.y.z:8088 NUCBOX_ROUTER=http://100.x.y.z:5000 \
  NUCBOX_STREETS=http://100.x.y.z:8080 npm start
```

`NUCBOX_STREETS` is the NucBox's own `server.js` (its `PORT`), the one with
`NUCBOX_STREETS_FILE` set. **It is asked only alongside `NUCBOX_SEARCH`**:
the panel asks the street index from inside its NucBox search, so with
`NUCBOX_SEARCH` empty every place — corners and streets too — goes to the
public geocoder as before, and `NUCBOX_STREETS` alone does nothing. Under
systemd they are more `Environment=` lines in the unit (`sudo systemctl
edit uberscan`, then under `[Service]`); on the owner's rig they go on the
line in `Start.sh` that starts the server. The server prints all three at
startup when any is set, and `curl
localhost:8080/api/nbx` says which it has. On the NucBox itself the same
settings point at `http://127.0.0.1:8088`, `:5000` and its own port.
`NUCBOX_TIMEOUT_MS` (3000) is how long
the server waits for any of them before saying the NucBox did not answer — the
whole question, connecting included, so a NucBox whose address routes
nowhere is given up on in that time too. Before that was so, a listener
that never accepted held the server 5 s on Node 22 and was still being waited
on at 15 s with an HTTP agent of Node 18's kind.

### What the panel does with them

Only after **⛶ Map**, the same press that is the consent to look places up at
all:

* **Search.** Each place is searched inside its card's **disc** — where the
  car was when that card came up (its GPS fix), out to the card's own
  distance plus half a mile — and, for a card read or taken while another
  order is in the car, the same distance round where that order ends too
  (its pinned door, or its area): such a card's miles may start there. The
  rig searches an offer's places the same way before ✓ Took, and the places
  report rebuilds those circles from the orders taken and not yet put down
  when the card came up. Up to ten candidates; a pin is used only if
  exactly one candidate is inside the disc, or every one inside is the same
  place, and only from a list that did not stop at ten: a cut list cannot
  show there is only one ("no pin for Starbucks — too many to be sure · the
  NucBox lists 10 at most"). A merchant is searched by name; a bracketed door
  ("Jimmy John's (1985 Vosk Parkway NW)") by that street address; "Street,
  Town" and the Trip Planner's door line by the street. The town is never
  sent and never used. An address with a house number is pinned only where
  the answer carries that number — asked for a door it does not hold,
  Nominatim answers the street ("no pin for 4821 Kestrel Dr — street found,
  not that door"). Every refusal is said under the map, refusal first: "no
  pin for McDonald's — 2 fit the card and disagree · within 9.4 mi of you",
  "...none fit the card · within 0.6 mi of you, nearest 1.2 mi". A card with
  no yardstick is searched within sixty miles, one with no fix across
  Georgia, under the same rules. The rig's own refusals — the `pin: none`
  line in its log, the order in the car's reason on `/api/status`, the drop
  row — say what the search measured, in map-view.js's words
  (`refusalWords`), the places report's too: "no such door in the reach's
  box" where the NucBox's bounded search held nothing, "door found 4.4 mi
  out, past the reach" where it answered the door outside the card's circle
  ("no such door" and "past reach" on the in-car line); never "not inside
  the card's reach" for a door nothing measured.
* **Road.** "+N mi out of your way" becomes **"+N road mi out of your way"**:
  the road from the car by the new pickup to where the order in the car is
  going, less the road from the car straight there. Never minutes — OSRM's
  durations have no traffic in them and the server drops them before a page
  can see them — and never a route through where the new job ends. Every
  refusal the straight line makes still stands; the router is asked only
  where the straight figure would have been printed. Two road figures are not
  printed, and the straight line stands with the reason: one below zero by
  more than the 0.05 mi the figure rounds away (OSRM routes the fastest road,
  not the shortest, so going by the pickup can come out shorter than the
  road it chose direct — "· router took different roads"), and one where
  OSRM had to move a point more than 0.2 mi to reach a road ("· a pin over
  0.2 mi off road").
* **The order in the car's restaurant.** While its Trip Planner still lists
  a pickup, the figure is measured against the run the car is committed to —
  the car, that restaurant, then the order's end — with the new pickup put
  before the restaurant or after it, whichever adds less, less the run
  without it; in road miles or straight lines alike, and the line says so in
  place of "out of your way": "+1.2 road mi incl. restaurant", "on your way
  by road incl. restaurant". Asked of the router gap by gap, two or three
  points a question. A restaurant with no pin, a pin its card refuses, or one
  that is a street with no number is said, never measured past: a figure to
  the end alone is the one that left the restaurant out. This card's own
  job, pickup to dropoff, is drawn along the road too; no figure comes of it.
* **Corners and streets, with the street index set.** A corner the card
  prints is asked as its two streets inside the card's disc, and pinned where
  they meet when one meeting is inside it, or every one inside is the same
  place (a fifth of a mile, as for any candidates). Otherwise it is refused,
  refusal first: "no pin for Juniper Cir… — 2 corners fit the card · within
  3 mi of you", "...none fit the card", "...its streets run together"
  (two names carried by one road), "...a street name not on the NucBox",
  "...not two street names". A corner is read as one only from the part
  before the card's comma: the 63 of the week's 403 corner dropoffs that
  came off the card with no comma (the reader lost it, and a town or the
  OCR's litter often runs on after the second street: "...& Maple Dr NE
  Solvane ll O Gok") are asked of Nominatim as a name, as before — the
  NucBox's inside the card's disc — and never of the street index. A
  street with no number is its stretch inside the disc — refused as "2 fit
  the card and disagree" when it is two streets of one name more than a
  mile apart — and its pin goes at the point
  of the stretch nearest the car, as a mark only: the card names the street,
  not where on it, so **no figure is measured to that point**. The figure
  is the straight line's at every point of the stretch, and it is stated
  only when that is one answer: "this pickup is on your way" when it is
  under half a mile everywhere, or the range when it is past half a mile
  everywhere and less than half a mile from least to most ("+3.7–4.2 mi out
  of your way — straight lines, not roads · whole street, no road figure").
  Otherwise it is refused, with how long the street runs there: "no figure
  for Northgate… — the street runs 1.4 mi in its card". Measured to the
  point nearest the car, a street running 8 mi past the car showed a true
  +1.5 as +0.6 and a true +0.4 as +5.1. The router is not asked: it
  measures one point. A street the index does not hold (outside its metro,
  say) is asked of Nominatim as before.
* **When the NucBox does not answer**, the panel falls back to the public
  geocoder for the places it could not ask, and to straight lines for the
  figure, and says which: "· NucBox down, public map used", "· NucBox router
  down" — and "· NucBox down, public map for the rest" when it answered some
  places first, whose pins are still its own. A router that answers there is no road between the points (OSRM's
  NoRoute, and only that) leaves the straight line too, with "· no road
  found"; any other refusal from OSRM is the router down. A question the
  rig's own server refuses is a bug in the page, said as one ("no pin for X
  — a bug: the rig refused the question"), and is never handed to the public
  map instead.
* **When the rig cannot reach the NucBox at all** — the owner's 9 Nov
  shift, when the car's hotspot ran out of data at 19:12 and every pin until
  00:27 was refused "NucBox down" with the NucBox up all night — the panel
  says so once every service has failed for a minute: a red chip at the
  front of the status row, "**NO NUCBOX** since 7:12 PM · pins and maps
  paused", the shift line standing down for it, and on its title and "…"
  the sentence and the likely fix: "Usually the rig has no internet: check
  the hotspot's data, or switch to the phone's hotspot." (A refused
  connection says the NucBox's services have stopped instead, and no route
  at all, ENETUNREACH, that the rig has no network.) A pin refused "NucBox
  down" is asked again 30 s, 1 min and 2 min later and then every 5 min for
  as long as its order is held, and the moment the health probe hears the
  NucBox again every such pin — ends, pickups, stores — and the card on the
  slot are asked again, six new searches a minute at most. The log says
  each change once: `nucbox: unreachable (search, route, streets) — timed
  out after 3 s, failing since 7:12:04 PM` and `nucbox: back after 4 h 12
  min; asking again for 3 pins`. NUCBOX_OFF_MS moves the minute.
* **How each place was found, drawn under the pins.** The card's disc as a
  faint dashed circle round its fix (blue, the car's colour; the order in
  the car's own card's disc in amber): the card's distance plus half a mile.
  It is what the PICKUP pin is refused past (red), and the order in the
  car's end past its own card's disc; the dropoff pin is held to no disc.
  With the NucBox answering, each of the card's places is searched inside
  it and a candidate past it is never used; with no NucBox, or one that
  could not be asked, the places go to the public geocoder in the 60 mi box
  round the car and then with no box, and only the pickup's refusal holds.
  Every candidate the NucBox sent is a small grey dot, a corner's every
  meeting the same; one past the disc's edge a hollow dashed ring; a
  numberless street's stretch inside the disc a line, solid when pinned and
  grey when refused, nothing of it outside the disc drawn. A refused place
  has no pin and its candidates say the caption's own refusal: pointed at or
  tapped, a mark's words show in one box across the map's foot, wrapped to
  the map's width, never in a tooltip beside the mark that the map would
  clip. A key across the map's foot names the marks that are on the map and
  no others, from "◯ card's reach · ● pin · ● also found · ○ outside" ("◯
  reach · ● pin · ● found · ○ outside" on the 3.5" hat); if drawing them
  failed it says "how each was found: not drawn", and the car, pins, runs
  and line under the map are drawn the same. It is drawn off the answers
  the walk already holds and asks nothing. The view is fitted to the car
  and the pins, never to the discs, which run past its edge when they are
  bigger: at each draw of the card (the car at once, again as each place
  lands, and once all are in), whenever the server sends a message while
  that card is on the glass and Map view is up (the same fit again, so a
  pan lasts until the next message), when ⛶ Map is pressed round to it,
  and once to take in the "you are here" dot if there is one when Map view
  opens; the dot moving never moves it. A card with no yardstick has no
  disc drawn: its sixty miles are not the card's reach. The public
  geocoder's one answer has no list behind it, so with no NucBox answering
  only the discs are drawn.

**On the pair line, a DoorDash card with its store and no customer.** With
one order in the car and its door pinned, a DoorDash card that prints its
store's door and "Customer dropoff" gets — with no press, of the NucBox
alone, as the card's own search is asked — the road the store adds and the
range the card's miles allow the customer, in the words that give way:
"pickup adds 0.4 mi · drop adds 0–3.8 mi (≈)", or "along your route (≈)"
when the most both can add is under 1.5 mi. The store's figure is exact
(its printed door on the NucBox, car → store → the order's end against car
→ the end, by road). DoorDash's "2 stops (5.2 mi)" is the whole job from
the car, so the customer is that less the road to the store, by road, from
the store: the range is the least and the most a customer anywhere that far
can add to the route (advice.js `alongRoute`), never a guessed door, and
DoorDash's map label plays no part. No NucBox, no pin, no held run, or the
card names its customer (the on-time hint's): nothing, as before. Road
miles only; it decides nothing. Off in lite, which has no NucBox.

`map.html` and the offers page still use the public geocoder: they place a
whole window of offers rather than one card's disc, and choosing among
candidates there is a different question that has not been answered. What
`map.html` can show of how a place was found is its own walk: each pin's
popup says whether it was found inside the box searched round where the car
was (its size read off the box: the 60 miles widened by half a grid step,
about 137 mi north–south by 134 east–west in Solvane), asked with no box, or
asked wide because the box found nothing — and a place answered wide and
outside its box is RINGED, a dashed ring round its filled dot: it was used.
Not hollow, which on the panel's Map view means a candidate that was not
used. A one-line key across the map's foot names the marks on it.

## Files

Which page answers what, who opens it and how many presses it is from the
panel: the **Where is what** table at the front of [rpi/README.md](rpi/README.md),
with a map of which file decides what and which suite checks each page.

| Path | |
|---|---|
| `index.html` | The keypad (**⌨ Type**, titled "$/hr Ride Calculator"): pay, minutes and miles typed by hand and the verdict on them, the **⚙︎ Targets** sheet and **☰ History**. The landing page at `/` on the full rig; one press from the driving screen |
| `styles.css` | Styling |
| `ui.js` | All of the app logic — browser only, never run under Node |
| `journal-client.js` | Hands an offer typed here, or read by the phone's scanner, to the rig's journal when there is one to answer |
| `server.js` | Zero-dependency static server; the Node entry point |
| `journal.html` | Every offer the scanner kept, and what it adds up to — including, under the orders taken, where an offer's $/mi sits among those seen (by app, trip length and time of day), each app's card minutes against the real ones, real $/hr by the card's $/mi, and how many verdicts would flip with the measured time. Descriptions of the record, not rules: nothing there moves a verdict |
| `map.html` | Puts a whole range of places on a map, to check whether the rig is right about where the work happened — one pin per place, with the pins that landed in another state drawn in red and listed rather than allowed to set the view, a toggle for the positions the rig's own GPS recorded — only those its one fix-quality gate passed, with the refused ones counted — and a dot for where the car is now, with a circle the size of the GPS's own error. Needs a network; asks nothing until you press the button. The page is called **Map**, reached from the parked pages' bar (⚑ Map) or the panel's "…" sheet, with the parked pages' ways in its header. Shut in lite |
| `map-view.js` | The deciding behind both maps with no map in it — the geocoder, its one-request-a-second rule, the box drawn around where the car was, the test for a pin that cannot be in this shift, and the panel's NucBox search inside a card's disc and its road detour (see *The NucBox at home*). Runs under Node, which is what lets the rate limit be checked against a fake clock |
| `streets.js` | The NucBox's street index: where two named streets meet, and the stretch of one street inside a box, answered by the NucBox's own `server.js` from the file `tools/street_index.py` makes, and relayed by the rig's (see *The NucBox at home*) |
| `pagebar.js` | The parked pages' shared bar (Offers, Shift, Snaps, Map): takes ◂ Live and ⤳ Route off where there is no scanner and ◷ Shift and ⚑ Map off on lite, the ways that would lead nowhere there |
| `food-areas.js` | Where the restaurants are, grouped into the commercial areas they cluster in, for the map page's 🍴 Restaurants layer and its area ranking, from the file `tools/food_index.py` makes and the NucBox's `server.js` serves at `/api/food` (see *The restaurant map*) |
| `live.html` | The driving screen: the rig's verdict, the phone as the camera sees it, and the controls used while moving |
| `live.html?route` | The route view: the driving screen's Map view, read-only (every POST is refused), for the phone over the VPN. Its bar holds **▤ Offers** and **◷ Shift**. Linked as **⤳ Route** from the offers page and the keypad (on a machine with a camera) |
| `snaps.html` | Every **📷 Snap** the rig has kept, newest first, with a link to open or save each file. The control is on the driving screen, in the row with the connection dot; one press keeps a screenshot of the rig's own display, the camera's last picture with its age, and what `/api/status` said, and says which of those it could not keep and why. **⤓ one file** saves a snap as a single `.html` to share — the pictures inside it, the records as text and as the files themselves, nothing it needs a network for; tick several, or take one **with the newer** ones (the series it starts), and they are one file, oldest first. A snap can carry a short note ("trip planner"), typed here so the press on the driving screen stays one click. Linked from the offers page. See [rpi/README.md](rpi/README.md) for the screenshot tool it needs |
| `shift.html` | Today's shift on the phone, read-only: what `tools/shift_report.py` says about it — the totals off the GPS log, each order's card against what it really took, how each order's end was pinned — through `GET /api/shift`. No address, no coordinate, no control but the way back. Linked from the route view (**◷ Shift**) and the offers page's Today tab. Shut in lite |
| `scan.html`, `scan.js`, `scan.css` | The phone's own scanner — a photo of the offer card, read on the phone; see [SCANNING.md](SCANNING.md) |
| `offer-parser.js` | Turns the text off a card into pay, minutes and miles — one corpus, shared with the Pi's port |
| `vendor/` | The OCR engine the phone's scanner runs, kept here so the page works with no signal |
| `card-words.js` | What the offer card says, shared by the driving panel and the lite card: CHECK THE PHONE and its reasons when a card has no payout to price, and the raw $/hr and $/mi (pay over the card's time and over its miles, nothing taken off, `--` where either is unknown or the verdict was withheld). Display only — nothing in it decides an offer |
| `build-watch.js` | Which build an open panel came from, shared by the driving panel and the lite card: the server stamps its build at boot (`build` on /api/status), and a page that sees a newer one loads itself again once, only when nothing is on it, and otherwise says "new version — reload". Nothing in it decides an offer |
| `advice.js` | What target the offers themselves argue for — shared, and tested on its own |
| `trends.js` | The offers page's Trends tab: the server packs every offer in the range, the page sums it — shared, and tested on its own |
| `earnings.js` | What the app actually paid, read off screenshots of its earnings screen, and which order on file each trip was: the reader (Uber's Earnings Activity; DoorDash's has a place and no reader yet — no screenshot of it has been seen), one trip however often it is uploaded, and the match. No I/O; `server.js` keeps the pictures and the rows. Tested on its own over `tests/fixtures/earnings.json`, and on drawn screenshots through the real tesseract |
| `assemble.js` | Where the order in the car ends: an address the scanner read, a Trip Planner over one page or several, a lone dropoff on a single-trip card — each value on the hold with where it came from (press, label, planner, card, seen). No I/O; `server.js` writes and says what it decides. Tested on its own over `tests/fixtures/sequences.json` |
| `sw.js` | Offline cache — stale-while-revalidate, so a changed file is picked up on the next open. `SHELL` is a convenience to bump when a page changes; `BLOB` is the OCR engine, bumped only when that changes |
| `manifest.webmanifest` | Home-screen install metadata |
| `tools/make_icons.py` | Regenerates the icons in `icons/` |
| `tools/make-cert.sh` | `npm run cert` — local certificate authority for https |
| `tools/street_index.py` | Makes the street index once, on the NucBox, from the Georgia extract it already holds — osmium-tool for the cutting, Python's standard library for the rest |
| `tools/install-sync.sh` | Puts the rig's journal on a timer to the machine at home; see the rig's README |
| `tools/places_report.js`, `tools/places_nightly.sh` | The NucBox's offline report of where good offers start, and its nightly rebuild; see *Where the good offers start*. The page is laid out by `tools/report/render.js` and run by `tools/report/page.js`; the NucBox serves it at `/places/` as the **Places report (NucBox)**, and the rig answers 404 there |
| `tools/report_check.js` | The reports checked against the real journal on the NucBox, aggregates only; see *Checking the reports against the real journal* |
| `tools/measure_dd_miles.js` | Whether DoorDash's printed miles start at the car or at the store, measured on the NucBox against its router and search, ids and figures only; see *Where DoorDash's printed miles start* |
| `tools/autoupdate.sh`, `tools/install-autoupdate.sh` | The update of the rig (hourly, when quiet, once a driver day) and the NucBox (nightly) — fetch the gated branch, fast-forward, restart, check, roll back — and the timer that runs it; see *Updating itself* |
| `tools/strategy.js` | What $/hr to expect and what holding out for a line paid, off the record: one computation for the report's Strategy tab and `tools/shift_report.py --strategy`; see *The Strategy tab* |
| [`lite/`](lite/README.md) | The lite edition: the camera, the reader and one big card on a display with nothing to touch, on at boot — the full rig with its experimental half switched off by one flag (`LITE=1`), not a copy of it. Its page, its server switch, its installer and kiosk, and its parts list; see [lite/README.md](lite/README.md). Its two pages: `lite/lite.html`, the card itself (where `/` goes on a lite rig), and `lite/waiting.html`, what the kiosk shows from the checkout as a file while the server is still starting |
| [`CLAUDE.md`](CLAUDE.md) | What a new working session needs before it starts: the lite decision and its rules, the standing conventions (twin parsers, signed commits, privacy, branches) and the settled list. Short on purpose; AUDITS.md has the reasons |
| [`AUDITS.md`](AUDITS.md) | What has already been looked at: what is known and still open, and — the point of the file — proposals that were checked against the code and found to be wrong, so the same ground is not dug twice. Read it before starting anything that sounds like an improvement |
| [`AUDITS-DONE.md`](AUDITS-DONE.md) | AUDITS.md's Done half: what was found and fixed, with the commit and the checks that hold it. Split out when the one file reached the repo's one-megabyte cap; holds the harness, the reader, the order in the car and the maps |
| [`AUDITS-DONE-2.md`](AUDITS-DONE-2.md) | The rest of the Done half, from the GPS on, split off when AUDITS-DONE.md reached the same cap |

## Looking at a shift afterwards: the offers page

The verdict on screen answers one question and then it is gone. The questions
that need a season of offers behind them cannot be answered that way: what a
typical offer round here actually pays, whether Saturday evening is worth more
than Tuesday lunchtime, whether shop orders earn their shopping time, and
whether the target you set is the right line to be drawing.

So the Pi scanner keeps one line per offer it was confident about, in
`rpi/journal.jsonl`. **Offers ▤** in the live view opens the page that reads it:

* the **middle of the distribution in $/hr** — a quarter of offers below, the
  typical one, a quarter above. Every figure on the page is a rate, never the
  payout on the card: the total flatters a long job and punishes a short one,
  which is the whole reason this rig exists. Percentiles rather than an average, because $/hour is a
  ratio with a small noisy denominator and one misread leg produces exactly the
  long tail an average cannot survive.
* what share of offers your target would have had you take.
* **where to draw the line.** A target is not a wage — it is a decision about how
  long to wait, and setting it too high fails silently, because a screen full of
  PASS looks like discipline. This works out from your own journal what each
  candidate line would actually have earned, once the waiting between offers is
  counted, and says what your current target is costing. It shows its working, it
  leans deliberately low, and it says nothing at all until there is enough behind
  it to be worth acting on.
* **targets**, a box near the top: plain lines on what to aim for, worked out
  by `Advice.targets` on the server (`/api/journal`'s `targets`). Per
  three-hour block and for all hours: the $/hr your top 10% of offers start
  at (with the typical offer and the top quarter), the median real $/hr of
  your timed takes (put down at the door by the GPS or the app's screen, or
  a Drop the GPS finished; net of the car's cost like the card's), and the
  median and top-quarter $/mi of the offers that cleared your $/hr line —
  **the $/mi the good offers tend to have, to read and not to accept by**
  (ranking by $/mi earned 24% less on a replayed shift). One line from the
  replay below for all hours, its plateau and whether your target is inside
  it — never a line per block, which earned less on nights it was not fitted
  to. Then the towns, off the card's own town: named only where the ranking
  beats chance with the hours held still and the town's interval is clear of
  zero, otherwise "indistinguishable". Floors: 30 offers in a block for its
  percentiles, 5 timed takes for a median, 8 offers over the line for a
  $/mi, 8 offers on 2 shift days for a town; under them a line says "not
  enough yet" with its count. Nothing in it changes a verdict.
* **by time of day**, in three-hour blocks, each bar drawn on the same scale so
  the halfway mark is always your target.
* **rides against shop orders**, and beside it **rides against deliveries**:
  the card's $/hr and $/mi side by side for each kind — rides by Uber's
  product where five or more printed it — as the lower quarter, the middle,
  the upper quarter and the top tenth, with counts, over the range pressed;
  then the orders taken and timed the same way, off their records (real
  $/hr, and real $/mi where the GPS counted the miles). One sentence says it
  plainly ("Rides: median $36/hr against $24 for deliveries; $/mi $1.50
  against $4.00"), or "too few rides yet" under five. A description, not a
  rule: nothing in it reaches the panel, and what the app paid by kind is
  the Money tab's.
* **rides or deliveries in the list**: under the verdict chips, **All ·
  Rides · Deliveries**, and with Rides pressed a chip for each of Uber's
  products the range holds (UberX, UberXL, Comfort, ...). A ride is a card
  that printed its product — read off the card's top line or just before
  its payout, never guessed, and for an offer recorded before the field the
  server reads the kept card text again with the same parser and says so —
  else a two-leg card with none, "ride by card shape", which the line under
  the list counts apart. Each ride row carries its product as a tag. Works
  with the sorts (Best $/mi within UberX, say) and the range; this browser
  remembers the choice, and the every-offer CSV has a `product` column.
* **every offer**, grouped by day, with the day's count, median and total
  offered. Tap one and it opens to the whole record: what was on the card, what
  the rate was divided by and why it differs from the card's own minutes, what
  came off for the car, the verdict and the target it was judged against, and
  how the reading was made — which is what you need to hold an offer up against
  what the shift actually paid.
* readings the scanner was not sure of are **in that list too**, greyed and
  tagged, with the reason on each. They are left out of the figures above, but
  an offer missing from the record with nothing saying why is exactly what makes
  a record impossible to check.
* **the destination you revealed on your phone, on the row.** An offer card
  often prints “Customer dropoff” and no address, so where the job ends is
  unknown at the moment it matters most. Tap the dropoff on your phone and
  press **⌖ Scan** on the driving screen while the card is up, and the
  address goes on that offer's row — labelled as read off the phone rather
  than printed on the card, because the two are different kinds of evidence.
  It is also what puts the job on the map.
* **the stops on Uber's Trip Planner.** Press **⌖ Scan** with the planner
  up on the phone and the driving screen lists its stops in order, one line
  each — `▸ Dropoff by 4:18 · Pat Q. · 4821 Kestrel Dr, Harrowen` — between
  offers, until you press again, the order is put down or the next offer is
  recorded, which is when a read destination goes too; a panel reloaded in
  between shows the same. A notice on the card (the journal not saving, the
  phone too bright) comes first: the stops give way to it a line at a time and
  say how many they are. The planner prints no ZIP, so it is read by its own
  layout (the stop header, the name, “Expected by”, and the street and town
  under “Address”). With an order marked taken it is also read without a
  press whenever the card box shows a planner, at most once every ten seconds,
  off a whole screen whose title reads “Trip Planner” — the stops only, never a
  destination. When you press and the trip has exactly one
  dropoff — one on the screen, and both ends of the list in view: the title
  over the first stop and “Waybill” under the last — and its street and town
  read, that address becomes the order in the car's destination as any other
  read one does. **With ONE order marked taken, a planner of several dropoffs
  is that order's route** (the owner's decision, Nov 2026: Uber puts several
  stores and several customers under one offer): every dropoff goes on the
  order in the planner's order, the last its destination once “Waybill” has
  been read under it, with no press, and the driving screen says “3 drops”.
  A stop read on a later page joins the route; a delivered one leaves it when
  a read shows the list without it, never one due more than twenty minutes
  on. So ⌖ over the Trip Planner is now mostly unnecessary on Uber, and it is
  still there. With two orders marked taken the rig still does not guess
  whose door is whose without a cue (the card's street, the store, each
  order's time against the stops' “Expected by”): it says why under the stops
  (two dropoffs, the list cut off, the address unread) and leaves the order's
  destination as it was, and ⌖ over the navigation screen reads it as before.
  Each planner is also written to the journal as a row of its own, for the
  record only — nothing on the offers page reads it, and not at all with
  `"keepPlaces": false`. Map view routes the car through the planner's
  pickups and, once the destination is one of its dropoffs, every dropoff
  before it.
* **each order's own record.** When an order leaves the car — Drop, the
  chooser, the GPS at its door, the app's completion screen, a Took that
  replaced it, its own clock, a Took taken back — the server writes one row
  saying everything it knew about it: the card as offered (pay, minutes,
  miles, how many times it was read, the verdict and $/hr the panel showed),
  when it was offered, taken and put down and how, each pickup's store and
  door, where it was pinned and when the car stood there, the dropoff as
  filed and how its pin was found or why not, the miles on the rig's own
  odometer from the Took, the orders carried beside it, the snaps taken
  meanwhile, and what it did not know (an order brought back after a restart
  says its miles count from the restart). A Drop the GPS goes on finishing
  writes its row when the GPS sees the end, so the one row has the real end.
  Open a ticked offer's row for its **Order record**; **⤓ Download CSV** under
  "Order records" saves one row per order for the days shown — the day, the
  app, offered, taken and ended, how it ended, the card's pay, minutes and
  miles, the minutes it really took, the miles driven, the pay over each, the
  store, the pickup and the dropoff — made in your browser from what the page
  already has. DoorDash's map label is kept marked as a guess and is never a
  figure. The miles column is a **driven-miles record per order**, from the
  Took to the end: useful for a mileage record; what you do with it is yours.
* **what the app actually paid.** Uber's own figure for an order — and its
  tip, which can take hours to settle — is on its **Earnings Activity**
  screen, not on the card. Take screenshots of a day there (scroll and take
  more; they may overlap), then on the offers page press **Add earnings
  screenshots** in "What the app paid" and pick them all at once. The server
  reads each one, works out which order on file each trip was — by when it
  finished, the restaurant, the dropoff's street, and Uber's minutes and
  miles against the rig's — and the order's record then says **Card $6.50 →
  Paid $2.00 (base $2.00, tip pending)**, or **(base $5.51 + tip $19.54)**
  once it has settled; the records CSV gains `paid_total`, `paid_tip`,
  `tip_status` and `paid_minus_card`. Upload the day again later and a tip
  that was processing is updated; nothing is counted twice. Where more than
  one order fits (two from one chain minutes apart) it **needs you**: the box
  shows the two or three it could be, and one press files it. A trip with no
  order on file — the rig was off — is kept and listed as such. The
  screenshots stay on the machine they were uploaded to, in a folder no page
  is served from, and **Delete the screenshots** removes them once read,
  keeping what was read off them. Reading needs `tesseract` on that machine;
  where it is missing (the NucBox may not have it) the box says so and how:
  `sudo apt install tesseract-ocr`, then **Read again**. Descriptive, like
  the rest of the page: nothing the rig decides reads what was paid. Only
  Uber's screen can be read for now.

  **Rides vs deliveries: what the card said and what was paid.** Under the
  range's paid-against-the-card summary, one block holds rides against
  deliveries, over the matched trips in the range. A trip is a ride where
  Uber's own line says so (UberX and the rest), a delivery where it says
  "Delivery", and otherwise by the card's shape: two legs and no shop chip is
  a ride card, as the Rides and shop orders split reads it. Per kind: the
  trips matched, those whose tip has settled, and those whose tip is still
  pending — counted and left out of every paid figure, never read as $0. Then,
  as medians over the settled trips: the card's $/mi (its pay over its miles);
  paid before the tip and with it, over **Uber's miles from the earnings line**,
  and with it over the card's miles; the tip's share of what was paid, how far
  it lifts $/mi and how many trips it lifts by $0.25/mi or more; paid less card
  per trip, as a share of the card and per card mile, each with a 95% interval
  (advice.js's order-statistic one); and real $/hr where the rig timed the
  trip, the card's $/hr beside it. One line says it plainly — *Rides paid a
  median +$0.50/mi more than their cards once tips settled (n=10, 95%: +$0.25 to
  +$0.63); deliveries $0.00/mi* — and a strip draws each trip's card $/mi
  (hollow) against paid with the tip (filled). The figure per mile is over the
  card's own miles, because Uber's and the card's may count different
  stretches. Under 8 settled trips of a kind it says "too few settled rides
  yet" and prints no median; with no trip matched the block is not shown. The
  records CSV gains `trip_kind` (ride or delivery) as its last column, in the
  end-of-shift report's file too. Reading only, like the rest: nothing reaches
  the verdict, the target, the panel or any rule, and lite, which refuses
  `/api/earnings`, never shows it.

  **Uber paid per hour online.** On the Trends tab, a line on the week card
  and a fold under it: what Uber's uploaded screens say it paid, over the
  hours the rig was reading cards, for the range, by day and by weekday ×
  three-hour block. Only trips that started inside a run of scanning count,
  placed on the rig's clock by the card each was matched to (Uber's start is
  minutes before the rig saw it);
  trips with the rig off are listed apart as *trips outside a recorded run*
  and are in no rate. A day online with no upload is unknown, not $0: it is
  named and its hours are left out of every rate. Hours and trips beside each
  rate, "thin" under 2 h or 5 trips. Uber only; DoorDash's ticked card pay
  sits beside it as a floor, since its earnings screen is not read. Reading
  only, and off in lite with the rest of Trends.
* **tick the ones you took.** The scanner cannot see the Accept button and never
  touches it, so it cannot know — but you can tell it, and once you do the page
  shows what you actually worked against what you were offered, per day and
  overall.
* **close the shift.** One line at the top of the list — *Close the shift · Sun,
  Sep 20 — 1 ticked, 0 passed, 6 still unlabelled · 185 more on 4 other days*
  — that opens into the newest day's ACCEPT and CLOSE CALL cards nobody has
  answered for, newest first, each with **Took** and **Passed**. A card you
  passed on and never marked looks exactly like a job you took and never
  ticked, so the advice further down has to allow for every mix of them; each
  card answered here is one fewer. Press an answer again to take it back. The
  day is the list's own day, starting at 4am, and a night that runs past 4am
  is two of them: on that week Saturday ran to 4:43am, so the newest day is
  its last 29 offers. Two buttons under the line step to the day before or
  after, each naming that day and how many it still has unlabelled (*‹ Sat,
  Sep 19 · 86 unlabelled*), and the section stays on the day you stepped to
  while you answer. "Ticked" is the same count as the ✓ on that day's header
  in the list, a PASS card you took included. Once that day's Uber earnings
  screenshots are in, it first asks about the cards Uber says you took with no
  Took on record (*Uber paid $11.25* under each, a PASS card included), with
  the same Took and Passed: Took counts it as taken in every earned figure;
  Passed is your word only and leaves the earnings match as it is. Nothing is
  counted until you press.
* **hide the ones that were not offers.** The test card you present to check the
  rig still works is not a job you were given, and left in it drags every median
  toward whatever that card says. Hide one, or hide *every* reading of that card
  — now and in future — so checking the rig costs nothing.
* **see where one went, without leaving the list.** The map controls on a row
  open a sheet over the bottom of this page rather than a new tab, so three
  offers checked is three taps and not three tabs with the log lost behind
  them. Green is the pickup, amber the dropoff, and the caption measures the
  straight line between them against the distance the READING carries — and
  says whose figure that is, because on nearly half of these a decimal had to
  be put back while the card was read and the number is not the one on the
  screen. A straight line cannot beat the road, so a longer one means a pin is
  in the wrong place — but only where the reading vouches for the distance. A
  reading the rig would not finish or would not trust is no yardstick, and
  those pairs are reported as unchecked rather than accused. Driving time with real traffic is the one thing a pin cannot
  give, and the link to it is inside the sheet.

  Nothing is looked up until you press one of those controls. Some of these
  places are where customers live, and the rig never sends any of them
  anywhere by itself; the lookup happens in your browser, when you ask. Nor
  does anything that comes back change a figure on the page: every number here
  is still the one the card printed. A pin is for looking at, and what it is
  good for is being visibly in the wrong state.

If a line in that file is ever unreadable — a power cut mid-write, or a card
going bad — the offers page says so and says plainly that those offers cannot be
got back, and `rpi/doctor.py` fails on more than one with the instruction to
copy the journal off the card now. One is what a power cut costs; a number that
grows is the card.

Nothing is ever deleted. Ticking and hiding are appended as their own lines, the
same way the offers are, so a mis-tap on a phone in a moving car costs an entry
in a list rather than a row of data that took a shift to collect. Hidden offers
are out of every figure and every export; **show hidden offers** at the foot of
the list brings them back, and an **Undo** bar follows every tick, every answer
and every hide for a minute, for the mis-tap. Undo puts back exactly what was
there, which for a card nobody had answered for is no answer at all — not a
pass.
* a **CSV** of everything, for a spreadsheet.

Two things it is careful about:

* **it is a record of offers, not of trips.** The scanner cannot see the Accept
  button and never touches it, so nothing it writes knows which offers you took.
  What you ticked or marked passed yourself is kept separately, as its own line
  naming the offer and which screen it was pressed on — the driving screen, the
  offers list, or Close the shift — and is the only thing here that claims to
  know.
* **it stores where an offer went, and you can turn that off.** The merchant
  behind a "Pickup" label and the address printed after a leg are kept, because
  an offer read months ago is otherwise a row of figures that cannot be matched
  to any job you remember — and checking the record is the point of having one.
  Only what the card itself printed, never free text off the map behind it. They
  are in `/api/journal` and in the CSV.

  Uber writes that pair two ways. Sometimes the merchant has its branch in
  brackets and the destination follows, and the closing bracket is the seam.
  Sometimes there is nothing between them but a map-pin icon, which the camera
  reads as `7`, `9`, `©` or nothing at all — and on those the reader splits at
  the junction instead, because the destination is `<street> & <street>` and
  the merchant is not. Where there are two junctions and no bracket it stores
  neither half rather than guess which ampersand is the seam: a card with no
  destination is a gap, and a card claiming the job ended at the restaurant it
  started from is a wrong answer.

  It is a real trade: this is a record of where you were and when, it lives on a
  card in a vehicle, and it is copied to the machine at home. `"keepPlaces":
  false` alongside the other settings in `rpi/config.json` turns it off and
  changes nothing else, and the Trip Planner's stops follow it too, and so
  does each order's record, which then keeps times, counts and words and no
  store, door, dropoff or pin, and so does what the app paid, whose rows
  then keep the figures and the match and no restaurant or street. A
  destination read off the phone is still written on the `mark` and `pair`
  rows server.js writes whatever it says — the server does not read that
  setting — and that is open. A 📷 Snap keeps the card's places and the car's
  position whatever it says too: it is a picture of what the panel showed,
  kept on the Pi and not synced home. `--no-journal` keeps no record at all. Either way
  `rpi/journal.jsonl` is gitignored and, like everything under `rpi/`, the
  server refuses to serve the file itself.

## Where the good offers start: a report on the NucBox

`tools/places_report.js` is an offline report, run on the NucBox against the
copy at home. It is **not** a heat map on the rig — AUDITS.md's Settled-weight
entry on that is why — and nothing on the rig reads it. It answers "where and
what places turn up good offers" with a dot plot and a table, and says where
the answer is noise.

```sh
# on the NucBox, from the checkout (git pull first)
node tools/places_report.js http://localhost:8082 --out ~/places-report \
     --gps ~/gpslog --nominatim http://localhost:8088
xdg-open ~/places-report/index.html      # or copy the folder to a laptop
```

The NucBox's own server serves the report at `/places/` (from `~/places-report`,
or `PLACES_REPORT_DIR`), read-only and confined to that folder.

**From the offers page.** A row under the page's top figures, "Strategy &
places report", opens the report on its Strategy tab (`places/#strategy`).
`GET /api/placeslink` says where it goes: the server's own `places/` where it
has a report (the NucBox); else `NUCBOX_SITE`, if set; else the address
`rpi/sync.py` last reached, read from the `.synced` stamp it leaves beside the
journal — the machine that keeps the copy is the one that builds and serves
the report, so the rig already knows where it is. Only the address's scheme,
host, port and path are passed on (no password, query or token). With none of
the three the row stays hidden. From the rig the link leaves the car's
server, so it opens only where the phone reaches the NucBox too (the same VPN
the sync uses).

```sh
# on the rig, only if the sync goes somewhere other than the server that
# serves the report, or the rig has never synced:
NUCBOX_SITE=http://<the NucBox's address>:8082 npm start
```

`--since YYYY-MM-DD` narrows the window (the server sends at most 20,000
offers, and the report says when it was cut); `--gps` is the directory of
gpspipe logs, if the NucBox has them; without `--nominatim` the search goes
through that server's own `/api/nbx` relay when it has one set, else to
`http://localhost:8088`. The public geocoder is never asked. The NucBox's
answers are kept in `~/.cache/uber-scan/places-report-answers.json`, so a
second run asks nothing it asked before; delete that file to ask again.

What it does:

* **Places each pickup by the rig's own rules** (map-view.js, as the server
  pins a held order's pickup): a printed door by its door, a store's name by
  `pickPlace`, both inside the disc round the card's GPS fix and its own
  distance, and **only where one place answers**. A DoorDash pickup is asked
  by the door its card printed under the store's name first (`pickupLine`,
  or its line among the card's stores), as the rig asks it, and by the
  store's name only where the door placed nothing. A chain with several
  branches in reach, a card with no fix, a name the map does not hold: not
  placed, counted, and the pay gap between placed and unplaced printed with
  its test, shift day by shift day. A refusal is counted in the rig's words
  for what was measured: "no such door in the reach's box", "door found past
  the reach", "street found, not that door", "no place of that exact name in
  the reach's box", "a corner whose streets run together".
* **Ranks places, towns and a 2-mile grid** by each offer's $/hr against what
  the other cells paid in the same three-hour block (advice.js `matched`),
  with 95% bootstrap intervals, the median $/hr and pay, and the share the
  rig itself said take. The permutation test is advice.js `areas`, shuffled
  within blocks. A cell under 30 offers or 2 shift days is "too few" and not
  ranked.
* **Colours only what beats chance**: the grouping's test under 0.05 and the
  cell's interval clear of zero. Everything else is grey, "not
  distinguishable from the rest". The map (Leaflet, OSM tiles, needs the
  internet) draws one dot per place sized by its offers.
* **Where trips leave you**: for each order taken and put down at the door,
  the minutes until the next offer the rig said take, and what it paid, by
  the town and the 2-mile cell the trip ended in (the GPS log at the drop,
  else the dropoff's door).
* **Restaurants** (the owner, 26 Oct 2026: "Would it be possible to have a
  comparison of different restaurants and their pay?"; `restaurants.csv`,
  `restaurant_branches.csv`): one row per name on the card, every branch
  together, **no map pin needed**, so it holds the bare names (chains with
  several branches in reach, cards with no fix) that the Places tab cannot
  place, and the tab says how many of its offers were placed. The name is the
  pickup less Uber's bracketed street, and only where `searchPlan` reads a
  name (a door, street or corner is left out and counted); names merge by the
  rig's own store-name rule, the one the waits are joined by: Assemble
  `storeKey` (case, marks, a planner icon and a " – Town" tail aside) and
  `sameStore` (one i/l slip). A branch's own label ("#1155") stays its own
  name. Placed branches are listed under their restaurant (click ▸), with
  the unplaced rest as "not placed". Ranked, tested and coloured exactly as
  places are (30 offers on 2 shift days, the score against the other ranked
  restaurants in the same block, colour only where the test beats chance and
  the interval clears zero), with a dot plot; beside the score: median pay,
  $/hr and $/mi (read only), your take rate, real $/hr and real − card
  minutes on orders put down at the door by the GPS or screen, the store wait
  where the name cannot be a guess (for a chain, per branch only — and as the
  waits on record carry no place, a chain's branches go without), the add-on
  and stacked share, and the Uber · DoorDash counts. Under the floor a name is
  listed as "too few", unranked and uncoloured.
* An hour filter in the page, and CSVs of every table beside `index.html`.

**The second pass, experimental and descriptive** (the owner, 26 Oct 2026:
"Go ahead with all of them ... having $/mi data is also a good metric to
see"). One tab each, every table sortable by a click on its heading, every
table also a CSV. Counts, medians and intervals only: nothing in these tabs is
ranked by a test or coloured, and none of it is a rule (no $/mile rule, no
payout floor, no pace, no weekday term — AUDITS.md, Settled). An area needs 10
offers (or one take) for a row; an interval needs 10 values.

* **Your takes** (`takes_*.csv`): per place, town and cell, offers you took
  (the offer's id among `/api/journal`'s `taken`, server.js takenRuns) over
  offered, with a Wilson interval; **real $/hr** = pay ÷ (put-down − Took),
  only for orders put down at the door by the GPS or the app's screen (a Drop
  press can be early and is left out); **real − card** minutes and real ÷ card.
  A median needs 3 timed trips.
* **Uber vs DoorDash** (`apps_*.csv`): each app's n, median $/hr, median $/mi
  and the share taken, side by side. The app is the row's, else offer-parser.js
  `screenType` off its text.
* **$/mi** (`per_mile_*.csv`, and a column in the ranked tables): the offers
  page's payPerMile, pay ÷ card miles, median and interval, per app too —
  shown for reading, not as an accept rule.
* **Store waits** (`waits.csv`): the rig's measured waits (`waits`, server.js
  storeWaitsOut) beside a place's pay, joined by name (Assemble.sameStore) only
  where it is not a guess: no chain's name, one store of the name on record,
  one place of it in the report.
* **Strand risk** (`strand.csv`): per store, median card miles, where its taken
  trips ended (towns, and 2-mile cells only where "Where trips leave you"
  names them), its own minutes to the next take after them, and the wait its
  trips' towns predict.
* **Busy** (`busy_*.csv`, needs `--gps`): spells parked — every fix within
  150 m for 3 minutes or more, no fix gap over 5 minutes, **no order in the
  car** (every taken order's Took to put-down cut out) — by town (the NucBox
  Nominatim's name for the 2-mile cell's centre) or cell and three-hour block:
  hours waited, offers an hour, the share that saw a take and the minutes to it.
  10 spells on 2 shift days, or the row gives its n only.
* **Add-ons** (`stacking.csv`): per store, the share of offers that were an
  Uber add-on, more than one order, more than one dropoff, or an early look.
* **Gone quiet** (`quiet_*.csv`): each place's last offer, and a flag where
  the last 14 days (to the record's newest offer) brought far fewer offers per
  shift day out than before (30+ before, 3+ shift days since, 5+ expected,
  Poisson p < 0.05), or a lower hour-held score (10+ each side, rank test
  p < 0.05).
* **Trend** (`trend_*.csv`): each ranked place's and town's hour-held score by
  ISO week, weeks with 10+ offers only, drawn as a small line.

**The third pass** (the owner, 26 Oct 2026, after the first real run placed 8%
of pickups: "Go ahead with all three, fast track to experimental ... I am
trying to get the best offers which are higher than the median by a good
bit"). Experimental; the Settled list holds (no $/mile rule or payout floor —
a threshold below is a percentile of your own offers, to read; no pace
re-timing — the band is distance only; no weekday term; colour only where a
grouping beats chance and the interval clears zero).

* **Placement by the rig's whole search chain** (map-view.js NbxSearch, the
  chain server.js composes as doorChain): the door, the type word left out,
  the directional the other way, the street index's one street for a misread
  name, the street alone; corners by the street index; numberless streets by
  its `whole`; a refused door's candidates narrowed by the **distance band**
  (the card's own to-pickup miles by road, through the server's
  `/api/nbx/route`, at most `--road-asks` questions, cached). **The street
  index is asked even with `--nominatim`**: `--streets URL` (a relay's
  `.../api/nbx`, or a server with `NUCBOX_STREETS_FILE` loaded), by default the
  server's relay, else its own index; stdout says which ("street index: …").
  Every placement has a **level**: door, corner, name (a point) or band, area,
  street (approximate, with its spread). **Places** take a point, and an area
  only within 0.2 mi of a point of the same store or with its candidates
  within 0.3 mi; **the grid** every level within a mile; towns are unchanged.
  The Coverage tab counts placements by level and the refusal each stood in
  for (`coverage_levels.csv`), and re-measures the placed-vs-unplaced pay gap,
  points alone too.
* **Cards with no fix**: a printed door with its town or ZIP is searched in the
  driver's region (the box round every good card fix in the record, 5 mi wider
  each way; stdout and the Method tab give it), kept only at door or corner
  level with that town or ZIP at the pin. A store name with no fix stays
  unplaced: a chain is everywhere.
* **Store waits from the rig**: `--waits URL` (a server whose `/api/journal`
  carries `waits`, e.g. the rig's `:8080`), used when the main source has none
  — the NucBox's copy of the journal carries no store waits.
* **Drop presses timed by the GPS** (needs `--gps`): the stop the press
  belongs to — every fix within 100 m for a minute or more, beginning after
  the Took — that contains the press, else the first starting within 10 min
  after it (pressed on the way), else the last ending within 5 min before it
  (pressed late); the real end is that stop's end. No stop: still left out.
  Labelled `drop (gps-timed)`, counted apart, and used in real $/hr with a
  column saying how many. Chosen, not measured.
* **Best offers** (under Record; `good_*.csv`, `waiting_*.csv`,
  `top_share_tests.csv`, `dead_miles_*.csv`, `size_*.csv`):
  * *Top 25% / top 10%*: at or over the 75th / 90th percentile $/hr of every
    offer in the same three-hour block (30 offers for a block to have one);
    the thresholds are printed. Beside every main table's median: P75, P90
    (with a 95% interval) and the top-10% share, sortable.
  * *Good offers* (the rig's take, and both tiers) per town, cell, restaurant
    and app, and **per hour of waiting** there off the GPS spells, by area and
    three-hour block (10 spells on 2 shift days).
  * *Expected $/hr of working an area*: the pay of orders taken while waiting
    there ÷ (hours waited + their real hours), timed takes only; beside it,
    *if every top-10% offer seen there were taken* — offered, not earned, at
    the card's minutes.
  * *Does the top-10% share differ by area?* A permutation of the top-10%
    marks within each block (hours held), per town, restaurant, place and
    cell; coloured only where it beats chance and the group's interval clears
    zero; stdout names who did.
  * *Dead miles after a drop*: the GPS miles from the put-down to the next
    Took (within 90 min, the log unbroken), plus the next card's printed
    to-pickup miles, and the unpaid share, by dropoff town and cell (counts
    only, 10 trips to name a cell).
  * *Offer size*: short < 4 mi, 4–8, 8–12, 12+ by card miles, per town, app and
    restaurant: n, median and P90 $/hr, top-10% share, $/mi (read only).

### How the page is laid out

The report opens on an **Overview** (`#overview`): the few numbers that
matter, each a tile that links to the tab it comes from, with its n under it —
the best line to hold out for and the range that paid about the same, the
$/hr on shift at it (gross and net), offers per free hour, card against
actual, the typical offer, and the record (with the Strategy tab's own "thin"
warning where it gives one, and when the report was made). Under them the
Strategy tab's sentence on the best line, word for word; the curve, small;
time of day as bars (each block's $/hr on shift at its own best line, a tick
for taking everything; point estimates, no test between blocks); the Targets
tab's town lines; the share of pickups that could not be placed; the caveats
that used to head every tab ("Read before the numbers"); and every tab listed
under the question it answers. It works nothing out of its own.

The page is headed **Places report (NucBox)**, then its window, the offer
count and when it was made (with a link to the nightly checks when there are
any). Under that, a nav that stays at the top while a long table scrolls: a
row of four groups, and under it the chosen group's tabs, which scroll
sideways on a narrow screen. A press on a group opens the tab last open in
it. The groups and their tabs, in the order `tools/report/render.js`
(`GROUPS`) draws them:

* **Overview**: the Overview above.
* **What to take**: Strategy, Targets, Uber vs DoorDash, $/mi.
* **Where & when**: When & where (the offers page's Trends tab links here, to
  `#whenwhere`), Offers around you, Places, Restaurants, Map, Towns, Grid,
  Busy, Waited, Store waits, After a drop, Strand risk, Add-ons.
* **Record**: Best offers, Your takes, Gone quiet, Trend, Coverage, Method.

Under the nav, one line on every other tab ("Offered, not earned", the share of
pickups that could not be placed) links back to the Overview's "Read before
the numbers". Every tab's old address still works (`#targets`,
`#strategy`, `#best`, ...), and so does the id of a part inside one
(`#s-blocks`: the Strategy tab's blocks; `#s-quiet`, which the offers page's
Strategy tab links to). The Hours picker shows only on the tabs it changes.
On a phone the long tables start folded under their headings (tap one to
open it), the name column stays put while a table scrolls, and the curve is
drawn small enough to read; on a laptop everything is open.

### The Targets tab

The **Targets** tab (under What to take) gives the offers page's Targets lines word for
word (`Advice.targets`, one computation), over the report's window, with the
card's town as on the rig, the report's own town floor (30 offers on 2 shift
days, as its Towns tab), and its own real time (which also counts a Drop it
timed off the GPS log). Under them, per three-hour block, the richer areas
only the report has: the places, restaurants and 2-mile cells that beat
chance with their interval clear of zero (from the tables in the other
tabs), and, where GPS waiting spells exist, the town to wait in by top-10%
offers an hour and what working it paid. Descriptive, like the rest.

### The Strategy tab

The owner, 7 Nov 2026: "being able to know what is a good $/hr and $/mi
metrics to expect would help decide which offers to take and which to
decline." The Strategy tab (the first under What to take, and where the
offers page's link lands) answers from the record itself
(`tools/strategy.js`, one computation, which the end-of-shift report also
prints with `--strategy`; `strategy_curve.csv` beside the page):

* **Plain lines first**, each with its n: what the typical card showed, what
  cards turned into, the line that paid best per hour on shift and the range
  that paid about the same, the same per three-hour block, and how far to
  trust it.
* **What offers look like**: the panel's $/hr and the card's $/mi (pay over
  its miles, nothing off), quartiles and the 90th percentile, by app, block,
  weekday or weekend (a Saturday or Sunday shift day) and the card's town; and
  how many offers came in per hour with no order in the car.
* **How cards turn into actuals**: over the orders this report timed at the
  door (the Your takes tab's rule), actual over card minutes and GPS over card
  miles (the order record's odometer, else the GPS log), and the median card
  and actual $/hr, by app, card length, card $/hr, block and town — "card ÷
  ratio" is what a card in that band has turned into.
* **The accept-threshold curve**: for each line from $10 to $40, of the
  offers seen while free, those at the line or above arrive at λ an hour, pay
  pay(T) and take their card minutes × the measured actual/card ratio, and
  **effective $/hr on shift = pay(T) ÷ (1/λ(T) + time(T))**. Gross, and net
  of the running cost the rows carry on the miles driven. A point under 30
  offers is thin and is never the best; the flat region is every line within
  5% of the best; the band is a 95% interval with shift days resampled. Per
  block, app and weekday too, with the held-out check of a line per block
  beside them. The same on $/mi, for reading only.
* **Card vs paid**, once earnings screenshots have been uploaded (see *what
  the app actually paid*, above): what the app paid against the card for the
  orders a screenshot was matched to, by app, three-hour block and restaurant,
  each with its n; under five orders a group is marked thin, and an order
  whose tip is still processing is left out of every figure and counted
  beside them.

It describes the record; it is not an accept rule, it changes no verdict, and
nothing on the rig reads it (no $/mile rule, no payout floor, no pace, no line
tuned to the hour: AUDITS.md, Settled). It ignores stacking, so the curve
reads low by what a second order earns. It wants about 25 shift days and 20
timed orders before its best line is good to a couple of dollars, and says
"thin" until then.

### Every night, on the NucBox

`tools/places_nightly.sh` copies the rig's GPS logs over when the rig answers,
passes the rig's server as `--waits` when `RIG_URL` is set and answers, rebuilds the report into a new folder, and swaps it in only when the build
succeeded: `~/places-report` becomes a symlink to the newest build
(`~/places-report.d/`), replaced by one rename, so the page is never half
written and a failed night leaves the old report as it was (and exits
non-zero). It logs to `~/places-report.log`.

Its settings live in `~/.config/uber-scan/places.env` (the environment wins
over the file). The file is this NucBox's own and is never committed:

```sh
# ~/.config/uber-scan/places.env
RIG_HOST=pi@<the rig's address>        # unset: no copy from the rig
#RIG_SSH_KEY=~/.ssh/id_nightly         # a key with no passphrase, for cron
#RIG_GPSLOG=gpslog/                    # on the rig, under its home
#RIG_URL=http://<the rig's address>:8080  # the rig's server: its store waits (--waits)
#PLACES_RELAY=http://localhost:8081      # a server with NUCBOX_SEARCH/ROUTER/STREETS set (--relay),
                                         # when the journal's server has none: the router is the distance band's
#PLACES_SERVER=http://localhost:8082   # the server to read
#PLACES_NOMINATIM=http://localhost:8088
#PLACES_GPS=~/gpslog
#PLACES_OUT=~/places-report
#PLACES_LOG=~/places-report.log
#PLACES_SINCE=2026-09-01
#PLACES_JOURNAL=/var/lib/uberscan/journal.jsonl  # the copy's journal (the server's JOURNAL), for twin_ids
#PLACES_CHECKS=0                       # no diagnostics beside the report
```

**The diagnostics, every morning.** Before the swap the same run also runs
`node tools/report_check.js` against `PLACES_SERVER` and `python3
tools/twin_ids.py` against `PLACES_JOURNAL`, and keeps what they print as
`checks.txt` and `checks.html` beside the report — the header's **nightly
checks** link, `/places/checks.html`. Both print counts only (each is held to
it by its own suite), so the double-filed cards' breakdown is there to read
without running anything. A tool that fails or runs past `CHECKS_TIMEOUT`
(900 s) is said on the page and in the log, and the night still succeeds: the
report is the job. Set `PLACES_JOURNAL` to the file the NucBox's server was
given as `JOURNAL`; left unset it is the checkout's `rpi/journal.jsonl`, the
server's own default.

Once, so rsync can reach the rig with no password from cron:

```sh
ssh-keygen -t ed25519 -N '' -f ~/.ssh/id_ed25519   # if there is no key yet
ssh-copy-id pi@<the rig's address>
ssh -o BatchMode=yes pi@<the rig's address> true && echo ok
```

Then `crontab -e` and add:

```
17 5 * * * bash ~/HTTP_Server/projects/uber_scan/tools/places_nightly.sh
```

**It holds real places, so it is written outside the repository** (it refuses
a path inside it) and is not to be committed. Dropoffs are counted by area
only: no door, name or position of a customer is written, and a 2-mile cell
with fewer than 10 trips is not named at all.

### Checking the reports against the real journal

`tools/report_check.js` reads the journal the way the report does (through the
server, paging past its limit, and `/api/trends` for the offers page's Trends
tab) and prints **aggregates only** — counts, shares, the top 10/20/30/50%
cutoffs, settings and dates; never a place, a coordinate, a card's text, an id
or one trip's amount — so its output can be pasted back as it is:

```sh
# on the NucBox, from the checkout
node tools/report_check.js http://localhost:8082            # or --since 2026-09-01, --json
```

It says what was read (and whether the server cut it), the GPS fix coverage,
the cutoffs as Trends and the report each work them out, for every Trends
view and figure the cells meeting the floors and the cells coloured, hours
online by the one rule, the takes by each view's rule with the weeks they
disagree, each cost per mile on the rows and its dates, the share of offers
re-read, suspect, unread or re-offered (and which half of the re-offered rule
marked them, and whether its same-trip pairs agree on miles and minutes), how
many days old the newest offer is, and how long the main computations took. Nothing
is written; nothing on the rig runs it.

### Where DoorDash's printed miles start

Every DoorDash card ("2 stops (5.9 mi) · 28 min", "7.8 mi + 24 min") is one
leg with no printed total, so Map view states no detour figure and refuses no
pin by it: whether the figure counts the drive to the store has never been
measured. `tools/measure_dd_miles.js` measures it on the copy at home and
prints a verdict — A (from the car), B (from the store) or C (not shown) — by
rules fixed in AUDITS.md, Open, before it was first run:

```sh
# on the NucBox, from the checkout
node tools/measure_dd_miles.js http://localhost:8082 --router http://localhost:5000 \
     --nominatim http://localhost:8088 --gps ~/gpslog        # or --since 2026-09-01, --json
```

It prints counts, medians and p10/p90 by card shape, and the ids of any card
whose store lies farther from the car than its whole miles (confirmed by a
printed town or the order's own pickup pin, else "to look at"); never a
coordinate, a door or a store's name. Nothing is written, no cache either.

## Updating itself: the rig hourly, the NucBox at night

Every change used to reach the two machines only when somebody remembered to
`git pull` and restart each one. `tools/autoupdate.sh` does that pull itself,
from a systemd timer, and every way it can go wrong ends in a skip or a
rollback, said in one line. **The NucBox** runs it at **04:20** (plus up to ten
minutes), just after the 4am driver-day turn and long before the places report
at 05:17. **The rig** runs it **every hour** (at a random minute in the first
twenty), because a Pi in a car is off at 04:20 nearly every night.

**What "hands free" means for a rig that is only on while driving:** it
updates when it has been powered, quiet and still for the whole window —
parked with the engine running, on a charger at home, left on in the drive —
inside its hours, and at most once a driver day. A rig that is never on while
quiet never updates itself, and says so in nothing worse than a skip: then the
hand pull still works exactly as before (`git pull`, then `sudo systemctl
restart uberscan`). The restart is the cost: the panel and the scanner are gone
while uberscan.service comes back (its server answers in under a tenth of a
second on a desktop; the Pi's camera and reader take longer), which is why a
quiet window and not a clock is what lets it act. An open panel (live.html or
lite's card, on the rig or a phone) reconnects to the new server and loads its
own new version once, when nothing is on it: no offer up or read in the last
half minute, the car not moving, no order held and nothing being pressed
(build-watch.js, on /api/status's `build`). Until then, or after one try for
that version, its status row says "new version — reload".

* **Never during a shift.** On the rig it asks its own server first and
  skips on an order held, an offer or a reading in the last `QUIET_MIN`
  minutes, an offer in the journal that recent, the car moving, or a server
  up for less than the window (it forgets every age when it restarts, so a
  rig booted for a shift with no offer yet would otherwise look quiet). The
  window is **90 minutes**, not 60: a driver online can wait longer than an
  hour between offers with the phone in the mount. A server that does not
  answer is a skip too, the cautious side, and so is a Pi booted less than 30
  minutes ago. On the NucBox, which has no scanner, the question is only
  whether it answers.
* **The rig's hours, and once a day.** `UPDATE_HOURS` (default `22-10,14-16`:
  everything but the lunch rush, 11:00–13:59, and the dinner rush,
  17:00–21:59; a list of hours and ranges that may wrap midnight, empty for
  any hour) and `DAILY_CAP`: after an update, none until the next 4am turn.
  These two are only the clock, so they are said in the journal and leave the
  status file showing what last happened.
* **Fast-forward only, on a clean tree.** Tracked changes, a local commit, a
  checkout on another branch, an untracked file the update would overwrite:
  skipped and said, never stashed, reset or cleaned. Only the configured
  branch is fetched (`main` by default, the one the test gate moves).
* **Checked after, and rolled back.** After the merge it restarts the server
  (`uberscan.service`, and lite's `uberscan-kiosk.service` where there is one;
  on the NucBox, the manager's own command) and waits for `/api/status` to
  answer **from the new process** (`upMs` says how long it has been up) and,
  on the rig, for the scanner to stay up. If not, it resets to the exact
  commit it was at, restarts again, and records "rolled back" — and does not
  try that commit again; the next one on the branch is taken as usual. The
  merge is marked pending in the status file before it is made, so a car
  switched off before the check finishes is finished by the next run, at any
  hour: kept if the server passes the same health check (a process started
  after the merge, still the same one a moment later, its scanner staying
  up), rolled back if it does not. Just before
  the merge it asks again whether a shift began during the fetch.
* **No installs.** A change to a requirements file, `package.json`'s
  dependencies or `lite/install.sh`'s package list is skipped with "needs a
  manual update". A changed installer is taken and noted, to be re-run when
  convenient.
* **One at a time.** It holds a lock; on the NucBox the lock is
  `places_nightly.sh`'s own, so an update and the report never overlap. On the
  rig a running sync is waited out by skipping.

**On the rig** (once `rpi/install-service.sh` or `lite/install.sh` has made
the service), from the checkout:

```sh
git checkout main                       # once: it follows the gated branch
sudo bash tools/install-autoupdate.sh rig
```

A rig the HTTP Server Manager starts (Start.sh as one of its programs, with no
`uberscan.service`) is restarted the way the manager's button does it: give
the same `--restart-cmd` as on the NucBox below. The settings file it is kept
in is readable by the update's own account only, since a command that asks the
manager's API carries its token.

**On the NucBox**, from its checkout, with the command the manager's
"Restart Uber Scan" button runs (the installer asks for it, and says how to
find it, when it is not given):

```sh
git checkout main
sudo bash tools/install-autoupdate.sh nucbox --restart-cmd 'THE RESTART COMMAND'
```

The NucBox's unit runs as the checkout's owner, so the restart command runs as
the account that pressed the button (`--root` if it must be root). Both
installs run the update once with `--dry-run` to show the fetch works from a
timer: a key with a passphrase cannot fetch unattended, and it says so. On the
rig, `--quiet-min N` and `--hours LIST` set the window and the hours.

**Other programs on the same checkout** (the NucBox's streets relay,
`uberscan-streets.service` on 8081): `--also-restart uberscan-streets` restarts
that unit after the server and again after a rollback, and the update rolls
back if it does not come back up and stay up. Run as the owner, the installer
lets the update `sudo systemctl restart` exactly those units and nothing else
(`/etc/sudoers.d/uberscan-update`). Re-running the installer keeps the restart
command and units already in the settings; `--also-restart none` clears them.

**The last outcome:** `bash tools/autoupdate.sh --status`, the file
`rpi/update-status.json` (gitignored), `journalctl -u uberscan-update`, or the
`update` field of `/api/status` (`{outcome, words, ageMs, from, to}`) —
display only, nothing on the driving bar.

**Off:** `sudo bash tools/install-autoupdate.sh off` (or `ENABLED=0` in
`/etc/uberscan/autoupdate.env`). **Pinning a branch:** `--branch NAME`, with
the checkout on that branch — `experimental` takes ungated work as the hand
pull did; a lite rig can follow `lite` once that branch exists. The settings
file also holds `PORT`, `QUIET_MIN`, `UPDATE_HOURS`, `DAILY_CAP`,
`RESTART_CMD` and `LOCK`, and is read fresh on every run. **Signed commits only:** `--verify-signed` takes a commit
only when `git verify-commit` passes on it, which needs git's signature
checking set up for the account that runs the update (for SSH signatures, a
`gpg.ssh.allowedSignersFile`); it is off by default.

## What the server will not serve

`server.js` sits on a LAN, on plain http, with no authentication — every file
under the project root is one GET away from anyone on the same wifi. That is
fine for a page of HTML and was not fine for `ssl/`, which holds the **private
key of the certificate authority** `make-cert.sh` asks you to install on your
phone as a trust anchor. Anyone who fetched it could mint a certificate your
phone would believe, for any site. It was served with a 200.

`ssl/`, `rpi/`, `node_modules/`, dotfiles and anything ending `.pem`/`.key`/
`.crt` are now refused outright, and paths are re-checked after following
symlinks rather than only being resolved lexically — resolving a path proves
nothing about where a link inside the root actually points.

The earnings screenshots the offers page uploads are a picture of your pay and
of every street you delivered to that day. They are kept in `earnings/` beside
the journal — `rpi/` unless `JOURNAL` moves it — under names whose endings
(`.shot`, `.ocr`) are not a kind of file the site is made of, so they are not
served wherever that folder ends up, and no endpoint hands one back: the page
gets what was read off them, never the picture.

If you ran an earlier version on an untrusted network, regenerate the CA
(`rm -rf ssl && npm run cert`) and re-install the new one on the phone.

## Notes

Uber's quoted trip time is the *driving* time. Whether you count the pickup drive
matters more than almost anything else in this calculation — a $9 offer that is
"12 minutes" is often 20 minutes door to door, which is $27/hr on paper and
$16/hr in reality. Pickup padding exists for that; set it to your honest average.
