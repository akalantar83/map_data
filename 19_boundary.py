"""Build the District 18 boundary polygon (WKT, bbox, GeoJSON)."""
import json
import osmium
from shapely.geometry import LineString, Point, mapping
from shapely.ops import polygonize, unary_union

PBF = "data/iran.osm.pbf"
RID = 6729503

# pass 1: member ways
ways = []
class RH(osmium.SimpleHandler):
    def relation(self, r):
        if r.id != RID:
            return
        for m in r.members:
            if m.type == "w" and m.role != "inner":
                ways.append(m.ref)

RH().apply_file(PBF, locations=False)
print("outer ways:", len(ways))

# pass 2: node refs of those ways
need = set()
class WH(osmium.SimpleHandler):
    def way(self, w):
        if w.id in set(ways):
            need.update(n.ref for n in w.nodes)

WH().apply_file(PBF, locations=False)
print("nodes needed:", len(need))

# pass 3: coords
coords = {}
class NH(osmium.SimpleHandler):
    def node(self, n):
        if n.id in need:
            coords[n.id] = (n.location.lon, n.location.lat)

NH().apply_file(PBF, locations=False)
print("coords:", len(coords))

pts = [coords[n] for n in need] if False else None

# rebuild way lines in order
import pickle
way_nodes = {}
class W2(osmium.SimpleHandler):
    def way(self, w):
        if w.id in set(ways):
            way_nodes[w.id] = [n.ref for n in w.nodes]
W2().apply_file(PBF, locations=False)

lines = []
for wid in ways:
    p = [coords[n] for n in way_nodes.get(wid, []) if n in coords]
    if len(p) >= 2:
        lines.append(LineString(p))

polys = list(polygonize(unary_union(lines)))
print("polygons:", len(polys), [round(p.area, 6) for p in polys])
poly = max(polys, key=lambda p: p.area)
if poly.geom_type == "MultiPolygon":
    poly = max(poly.geoms, key=lambda g: g.area)
print("vertices:", len(poly.exterior.coords))
cx, cy = poly.centroid.x, poly.centroid.y
km2 = poly.area * 111.32 * 111.32 * __import__("math").cos(__import__("math").radians(cy))
print("centroid:", round(cx, 5), round(cy, 5), "area km2:", round(km2, 2))
print("bounds:", poly.bounds)

open("data/boundary_18.wkt", "w").write(poly.wkt)
minx, miny, maxx, maxy = poly.bounds
json.dump({"minlon": minx, "minlat": miny, "maxlon": maxx, "maxlat": maxy},
          open("data/bbox.json", "w"), indent=1)
json.dump({"type": "Feature", "properties": {"name": "منطقه ۱۸ تهران"},
           "geometry": mapping(poly)},
          open("data/boundary_18.geojson", "w"), ensure_ascii=False)
json.dump({"area_km2": round(km2, 2), "centroid": [round(cx, 5), round(cy, 5)]},
          open("data/boundary_18_meta.json", "w"), ensure_ascii=False, indent=1)
print("written")
