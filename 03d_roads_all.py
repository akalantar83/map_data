"""Write every routable road way (named or not) for the walking graph.

raw_roads.jsonl keeps only ways with `name`. Unnamed service roads and footways
are then missing from the graph, and every junction with one of them looks like
a dead end. This file adds data/raw_roads_all.jsonl with all highway ways.
"""
import json
import math
import pickle

import osmium

PBF = "data/iran.osm.pbf"
B = json.load(open("data/bbox.json"))
M = 0.002
MINLON, MINLAT = B["minlon"] - M, B["minlat"] - M
MAXLON, MAXLAT = B["maxlon"] + M, B["maxlat"] + M
coords = pickle.load(open("data/node_coords.pkl", "rb"))

SKIP = {"construction", "proposed", "raceway", "bus_guideway", "platform",
        "elevator", "corridor", "abandoned", "disused", "razed"}


def hav(a, b):
    R = 6371008.8
    lon1, lat1 = a
    lon2, lat2 = b
    p1, p2 = math.radians(lat1), math.radians(lat2)
    dp = p2 - p1
    dl = math.radians(lon2 - lon1)
    h = math.sin(dp / 2) ** 2 + math.cos(p1) * math.cos(p2) * math.sin(dl / 2) ** 2
    return 2 * R * math.asin(math.sqrt(h))


n = 0
out = open("data/raw_roads_all.jsonl", "w")


class H(osmium.SimpleHandler):
    def way(self, w):
        global n
        t = {k: v for k, v in w.tags}
        hw = t.get("highway")
        if not hw or hw in SKIP:
            return
        if t.get("area") == "yes":
            return
        nds = [nd.ref for nd in w.nodes]
        if any(nd not in coords for nd in nds):
            return  # would cut the way and add fake ends
        pts = [coords[nd] for nd in nds]
        if len(pts) < 2:
            return
        if not any(MINLON <= p[0] <= MAXLON and MINLAT <= p[1] <= MAXLAT for p in pts):
            return
        length = sum(hav(pts[i], pts[i + 1]) for i in range(len(pts) - 1))
        rec = {"highway": hw, "__osm": "way/%d" % w.id,
               "__length_m": round(length), "__coords": pts if len(pts) <= 400 else pts[:400]}
        for k in ("name", "service", "access", "foot", "tunnel", "bridge"):
            if t.get(k):
                rec[k] = t[k]
        out.write(json.dumps(rec, ensure_ascii=False) + "\n")
        n += 1


H().apply_file(PBF, locations=False)
out.close()
print("all road ways", n)
