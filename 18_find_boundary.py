"""Find the administrative relation of Tehran District 18 in the Iran extract."""
import re
import osmium

PBF = "data/iran.osm.pbf"
PAT = re.compile(r"(۱۸|18)")

class H(osmium.SimpleHandler):
    def relation(self, r):
        t = r.tags
        if t.get("boundary") != "administrative":
            return
        name = (t.get("name") or "") + " " + (t.get("name:en") or "")
        if not PAT.search(name):
            return
        if "تهران" not in (t.get("name") or "") and "Tehran" not in (t.get("name:en") or ""):
            return
        print(r.id, "|", t.get("admin_level"), "|", t.get("name"), "|", t.get("name:en"),
              "| ref:", t.get("ref"), "| members:", len(r.members))

H().apply_file(PBF, locations=False)
