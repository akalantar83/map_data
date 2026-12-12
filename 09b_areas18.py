"""Rebuild a clean area layer for District 18 (zones level 10, neighbourhoods level 11).

Fixes:
 - includes the missing zone 2 (relation 21292190) that the old build dropped
 - removes the foreign sliver of another district's zone 3 (relation 21293051)
 - removes overlaps between neighbourhoods (smallest unit wins)
 - fills every gap so the units cover the whole district
 - measures area geodetically (WGS84), not with a fixed constant
"""
import json
import pickle

import osmium
from pyproj import Geod
from shapely import wkt
from shapely.geometry import GeometryCollection, LineString, Polygon, mapping
from shapely.ops import polygonize, unary_union

GEOD = Geod(ellps="WGS84")
district = wkt.loads(open("data/boundary_18.wkt").read())
coords = pickle.load(open("data/node_coords_big.pkl", "rb"))


def area_km2(geom):
    a, _ = GEOD.geometry_area_perimeter(geom)
    return round(abs(a) / 1e6, 3)


# ------------------------------------------------------------ read relations
rels = {}


class RH(osmium.SimpleHandler):
    def relation(self, r):
        t = dict(r.tags)
        ok = (t.get("boundary") == "administrative" and t.get("admin_level") in ("10", "11")) \
            or (t.get("place") in ("neighbourhood", "quarter", "suburb", "city_district")
                and t.get("admin_level") in (None, "10", "11")
                and any(m.type == "w" for m in r.members))
        if not ok:
            return
        rels[r.id] = {"tags": t,
                      "outer": [m.ref for m in r.members if m.type == "w" and m.role != "inner"],
                      "inner": [m.ref for m in r.members if m.type == "w" and m.role == "inner"],
                      "subs": [m.ref for m in r.members if m.type == "r"]}


RH().apply_file("data/iran.osm.pbf", locations=False)

need = {w for v in rels.values() for w in v["outer"] + v["inner"]}
ways = {}


class WH(osmium.SimpleHandler):
    def way(self, w):
        if w.id in need:
            ways[w.id] = [n.ref for n in w.nodes]


WH().apply_file("data/iran.osm.pbf", locations=False)
print("relations:", len(rels), "ways:", len(ways))


def rings(ids):
    lines = []
    for w in ids:
        pts = [coords[n] for n in ways.get(w, []) if n in coords]
        if len(pts) >= 2:  # 2-node ways are real ring edges too
            lines.append(LineString(pts))
    if not lines:
        return []
    return list(polygonize(unary_union(lines)))


def build(v):
    outs = rings(v["outer"])
    if not outs:
        return None
    geom = unary_union(outs)
    inn = rings(v["inner"])
    if inn:
        geom = geom.difference(unary_union(inn))
    return geom if not geom.is_empty else None


units, dropped = [], []
for rid, v in rels.items():
    geom = build(v)
    if geom is None or not geom.intersects(district):
        continue
    inter = geom.intersection(district).buffer(0)
    if inter.is_empty or inter.area <= 0:
        continue
    t = v["tags"]
    name = t.get("name") or t.get("name:en") or f"relation/{rid}"
    lvl = t.get("admin_level") or ("11" if t.get("place") == "neighbourhood" else "10")
    share = inter.area / geom.area if geom.area else 0
    # a zone that lies almost completely outside the district is another district's zone
    if lvl == "10" and share < 0.5:
        dropped.append({"osm_id": f"relation/{rid}", "name": name,
                        "inside_km2": area_km2(inter), "whole_km2": area_km2(geom),
                        "reason": "بیرون از مرز منطقه ۱۸"})
        continue
    units.append({"osm_id": f"relation/{rid}", "name": name, "level": lvl,
                  "place": t.get("place", ""), "geom": inter, "subs": v["subs"],
                  "old_km2": area_km2(inter), "note": ""})

print("units before clean:", len(units), "dropped:", len(dropped))

# --------------------------------------------------- overlaps + full coverage
report = {"overlaps_fixed": [], "gaps_filled": [], "dropped": dropped}


def parts(g):
    if g.is_empty:
        return []
    if isinstance(g, (Polygon,)):
        return [g]
    if isinstance(g, GeometryCollection) or hasattr(g, "geoms"):
        out = []
        for p in g.geoms:
            out.extend(parts(p))
        return out
    return []


for level in ("10", "11"):
    group = [u for u in units if u["level"] == level]
    group.sort(key=lambda u: u["geom"].area)  # smallest unit keeps the contested strip
    taken = GeometryCollection()
    for u in group:
        before = area_km2(u["geom"])
        u["geom"] = u["geom"].difference(taken).buffer(0)
        after = area_km2(u["geom"])
        if before - after > 0.001:
            report["overlaps_fixed"].append({"level": level, "name": u["name"],
                                            "lost_km2": round(before - after, 3)})
        taken = unary_union([taken, u["geom"]])
    gap = district.difference(taken).buffer(0)
    for piece in parts(gap):
        if piece.area <= 0:
            continue
        rp = piece.representative_point()
        near = min(group, key=lambda u: u["geom"].distance(rp))
        near["geom"] = unary_union([near["geom"], piece]).buffer(0)
        report["gaps_filled"].append({"level": level, "to": near["name"],
                                      "km2": area_km2(piece)})

for u in units:
    u["area_km2"] = area_km2(u["geom"])
    u["centroid"] = [round(u["geom"].representative_point().x, 5),
                     round(u["geom"].representative_point().y, 5)]

# neighbourhood -> zone
zones = [u for u in units if u["level"] == "10"]
for u in units:
    if u["level"] == "11":
        p = u["geom"].representative_point()
        z = next((z for z in zones if z["geom"].contains(p)), None)
        u["zone"] = z["name"] if z else ""
        u["zone_osm_id"] = z["osm_id"] if z else ""

# --------------------------- zone membership (OSM subarea tags) + shape check
# In OSM every zone is a boundary whose outer ring is the union of its
# neighbourhoods. Zone 5 has a single neighbourhood, so the two outlines can
# look like a copy. The check below proves this and catches the opposite case
# (a neighbourhood inside a zone that is not tagged as its subarea).
by_id = {u["osm_id"]: u for u in units}
report["zone_check"] = []
for z in zones:
    members = [by_id[f"relation/{s}"] for s in z["subs"]
               if f"relation/{s}" in by_id and by_id[f"relation/{s}"]["level"] == "11"]

    def shape_diff(ms):
        if not ms:
            return None
        return area_km2(z["geom"].symmetric_difference(unary_union([m["geom"] for m in ms])))

    diff = shape_diff(members)
    untagged = [u for u in units
                if u["level"] == "11" and u not in members
                and z["geom"].contains(u["geom"].representative_point())]
    added = []
    # a neighbourhood inside the zone whose area equals the leftover of the
    # zone ring belongs to this zone, even when OSM forgot the subarea tag
    if untagged and diff is not None:
        extra_km2 = sum(u["area_km2"] for u in untagged)
        if abs(diff - extra_km2) < 0.02:
            members = members + untagged
            added = [u["name"] for u in untagged]
            diff = shape_diff(members)
            for u in untagged:
                u["note"] = (f"در OSM برچسب زیرمجموعه بودن در {z['name']} ندارد، "
                              "ولی هندسه نشان می‌دهد داخل این ناحیه است")
    z["nbhd_list"] = "، ".join(m["name"] for m in members)
    z["nbhd_count"] = len(members)
    report["zone_check"].append({"zone": z["name"], "neighborhoods": z["nbhd_list"],
                                 "count": z["nbhd_count"],
                                 "zone_vs_members_km2": diff,
                                 "inside_but_not_tagged": [u["name"] for u in untagged],
                                 "added_by_geometry": added})
    if z["nbhd_count"] == 1 and (diff is None or diff < 0.01):
        only = members[0]
        z["note"] = (f"این ناحیه در OSM یک محله دارد ({only['name']})، "
                      "پس مرز ناحیه و آن محله یکی است")
        only["note"] = f"تنها محلهٔ {z['name']} است، پس مرز محله و ناحیه یکی است"

# ---------------------------------------------------------------- write files
feats, meta = [], []
for u in sorted(units, key=lambda u: (u["level"], -u["area_km2"])):
    props = {"osm_id": u["osm_id"], "name": u["name"], "level": u["level"],
             "level_fa": "ناحیه" if u["level"] == "10" else "محله",
             "place": u["place"], "area_km2": u["area_km2"]}
    if u.get("zone"):
        props["zone"] = u["zone"]
    if u.get("note"):
        props["note"] = u["note"]
    if u["level"] == "10":
        props["nbhd_count"] = u["nbhd_count"]
        props["nbhd_list"] = u["nbhd_list"]
    feats.append({"type": "Feature", "properties": props, "geometry": mapping(u["geom"])})
    meta.append({**props, "centroid": u["centroid"]})

meta.sort(key=lambda m: (m["level"], -m["area_km2"]))
json.dump({"type": "FeatureCollection", "features": feats},
          open("data/areas_18.geojson", "w"), ensure_ascii=False)
json.dump(meta, open("data/areas_18_meta.json", "w"), ensure_ascii=False, indent=1)
json.dump(report, open("data/areas_18_clean_report.json", "w"), ensure_ascii=False, indent=1)

tot10 = sum(m["area_km2"] for m in meta if m["level"] == "10")
tot11 = sum(m["area_km2"] for m in meta if m["level"] == "11")
print(f"district {area_km2(district)} km2 | zones {tot10} | neighbourhoods {tot11}")
for m in meta:
    print(m["level"], "|", m["name"], "|", m["area_km2"], "km2", "|", m.get("note", ""))
print("overlaps fixed:", len(report["overlaps_fixed"]), "gaps filled:", len(report["gaps_filled"]),
      "dropped:", len(report["dropped"]))
