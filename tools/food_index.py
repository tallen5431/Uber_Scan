#!/usr/bin/env python3
"""The NucBox's restaurant index: every place that sells food in the driver's
area, made once from the Georgia file it already has.

Run ON THE NUCBOX, where the extract is, with the same box as the street
index (tools/street_index.py):

    sudo apt install osmium-tool
    python3 tools/food_index.py ~/osrm/georgia-latest.osm.pbf ~/food.json \
        --bbox=W,S,E,N

and set NUCBOX_FOOD_FILE=~/food.json in the environment of the NucBox's own
server.js. The map page then draws where the restaurants are and groups them
into the commercial areas they cluster in (food-areas.js). Nothing here
downloads anything: it reads the file it is given.

WHY (the owner, Dec 2026): "a map of restaurants could be used to visualize
where they are clustered, since they're usually concentrated in commercial
areas, and it would help me find where those are around me instead of
guessing." The offers say what a pickup paid; they cannot say where the
restaurants are that never sent one. OpenStreetMap can.

WHAT IT KEEPS. Every node or way inside the box tagged as one of KINDS: the
places a delivery app picks up from. A way (a restaurant drawn as its
building) is kept at the middle of its corners. Relations (a food court drawn
as a multipolygon) are counted and dropped: a handful in a metro, and their
members are usually tagged themselves. A place with no name is kept — a row
of unnamed takeaways is still a commercial strip — and counted. Its
opening_hours, as written, for the maps' open-now counts (FoodAreas.openAt),
and a street address when it has a number and a street, for the panel's
"nearest big area" line (the owner, 19 Dec 2026).

    --bbox=W,S,E,N   the area, in degrees (required; never stored here, the
                     privacy rule street_index.py gives)
    --opl FILE       read osmium's OPL from FILE instead of running osmium
                     (the suite uses it where osmium is not installed)
"""
import argparse
import json
import os
import re
import shutil
import sys
import tempfile
import time

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from street_index import osmium, tags_of  # noqa: E402  (one OPL reader, not two)

FORMAT = 'uberscan-food/1'

# What a delivery app picks up from, as OSM tags it. Restaurants and their
# kin first; then the shops Uber Eats and DoorDash list beside them (a grocery,
# a convenience store, a pharmacy, a liquor store). Bars and pubs are kept:
# many deliver food. Order matters only for the file: a place is filed under
# its index here.
KINDS = (
    ('amenity', 'restaurant'), ('amenity', 'fast_food'), ('amenity', 'cafe'),
    ('amenity', 'food_court'), ('amenity', 'ice_cream'), ('amenity', 'bar'),
    ('amenity', 'pub'), ('amenity', 'pharmacy'),
    ('shop', 'supermarket'), ('shop', 'convenience'), ('shop', 'bakery'),
    ('shop', 'deli'), ('shop', 'alcohol'),
)
KIND_AT = dict(((k, v), i) for i, (k, v) in enumerate(KINDS))

REF = re.compile(r'^n(-?\d+)x(-?[\d.]+)y(-?[\d.]+)$')


def opl_from_osmium(source, bbox, work):
    """Cut to the box, keep the food places, put locations on the ways."""
    area = os.path.join(work, 'area.osm.pbf')
    food = os.path.join(work, 'food.osm.pbf')
    opl = os.path.join(work, 'food.opl')
    osmium(['osmium', 'extract', '--bbox', ','.join('%g' % v for v in bbox),
            '--strategy', 'complete_ways', '--overwrite', '-o', area, source])
    by_key = {}
    for k, v in KINDS:
        by_key.setdefault(k, []).append(v)
    osmium(['osmium', 'tags-filter', '--overwrite', '-o', food, area]
           + ['nw/%s=%s' % (k, ','.join(vs)) for k, vs in sorted(by_key.items())])
    osmium(['osmium', 'add-locations-to-ways', '--overwrite', '-f', 'opl',
            '-o', opl, food])
    return opl


def kind_of(tags):
    for k in ('amenity', 'shop'):
        i = KIND_AT.get((k, tags.get(k)))
        if i is not None:
            return i
    return None


def address_of(tags):
    """A street address a phone's navigation takes: the number and the street,
    and the town when the mapper gave one; None without a number and a street
    (a bare street sends the phone to its middle)."""
    num = (tags.get('addr:housenumber') or '').strip()
    street = (tags.get('addr:street') or '').strip()
    if not num or not street:
        return None
    town = (tags.get('addr:city') or '').strip()
    return '%s %s%s' % (num, street, ', ' + town if town else '')


def index_of(lines, bbox, source):
    """The index, and what was dropped and why, from OPL lines."""
    w, s, e, n = bbox
    places = []
    dropped = {'relation': 0, 'no location': 0, 'outside the box': 0}
    unnamed = 0
    for line in lines:
        kind = line[:1]
        if kind not in 'nwr':
            continue
        fields = {}
        for f in line.rstrip('\n').split(' '):
            if f:
                fields[f[0]] = f[1:]
        tags = tags_of(fields.get('T', ''))
        k = kind_of(tags)
        if k is None:
            continue            # a way's corner, carried along untagged
        if kind == 'r':
            dropped['relation'] += 1
            continue
        if kind == 'n':
            try:
                x, y = float(fields['x']), float(fields['y'])
            except (KeyError, ValueError):
                dropped['no location'] += 1
                continue
        else:
            seen, xs, ys = set(), [], []
            for ref in (fields.get('N') or '').split(','):
                m = REF.match(ref)
                if m and m.group(1) not in seen:
                    seen.add(m.group(1))
                    xs.append(float(m.group(2)))
                    ys.append(float(m.group(3)))
            if not xs:
                dropped['no location'] += 1
                continue
            x, y = sum(xs) / len(xs), sum(ys) / len(ys)
        if not (w <= x <= e and s <= y <= n):
            dropped['outside the box'] += 1
            continue
        name = (tags.get('name') or '').strip() or None
        brand = (tags.get('brand') or '').strip() or None
        if not name and not brand:
            unnamed += 1
        hours = (tags.get('opening_hours') or '').strip() or None
        places.append([round(y * 1e6), round(x * 1e6), k, name, brand, hours, address_of(tags)])
    # The same spot and name twice is one place drawn twice (a node inside its
    # own building's way, which mappers do): kept once.
    seen, out = set(), []
    for p in places:
        key = (round(p[0], -2), round(p[1], -2), p[3] or p[4])
        if key in seen:
            continue
        seen.add(key)
        # Two trailing nulls are not written: an index with no hours or
        # addresses anywhere is the size it was.
        while len(p) > 5 and p[-1] is None:
            p.pop()
        out.append(p)
    dropped['the same place twice'] = len(places) - len(out)
    doc = {'format': FORMAT, 'e': 6, 'bbox': list(bbox), 'source': os.path.basename(source),
           'kinds': ['%s=%s' % kv for kv in KINDS],
           'fields': ['lat', 'lon', 'kind', 'name', 'brand', 'hours', 'address'],
           'places': out}
    return doc, dropped, unnamed


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('source', help='the .osm.pbf (or .osm) to read')
    ap.add_argument('out', help='where to write the index (JSON)')
    ap.add_argument('--bbox', required=True,
                    help="W,S,E,N in degrees: the driver's metro, with a margin")
    ap.add_argument('--opl', help="read osmium's OPL from this file instead")
    a = ap.parse_args(argv)
    try:
        bbox = tuple(float(v) for v in a.bbox.split(','))
    except ValueError:
        bbox = ()
    if len(bbox) != 4:
        sys.exit('--bbox is W,S,E,N')
    t0 = time.time()
    work = None
    try:
        if a.opl:
            opl = a.opl
        else:
            work = tempfile.mkdtemp(prefix='food-')
            opl = opl_from_osmium(a.source, bbox, work)
        with open(opl, encoding='utf-8') as f:
            doc, dropped, unnamed = index_of(f, bbox, a.source)
    finally:
        if work:
            shutil.rmtree(work, ignore_errors=True)
    tmp = a.out + '.part'
    with open(tmp, 'w', encoding='utf-8') as f:
        json.dump(doc, f, separators=(',', ':'), ensure_ascii=False)
    os.replace(tmp, a.out)
    hours = sum(1 for p in doc['places'] if len(p) > 5 and p[5])
    addrs = sum(1 for p in doc['places'] if len(p) > 6 and p[6])
    print('kept %d places (%d with no name or brand, %d with opening hours, %d with an address); '
          'dropped %s; %.1f s; wrote %d bytes to %s'
          % (len(doc['places']), unnamed, hours, addrs,
             ', '.join('%d %s' % (v, k) for k, v in dropped.items()),
             time.time() - t0, os.path.getsize(a.out), a.out), file=sys.stderr)
    return 0


if __name__ == '__main__':
    sys.exit(main())
