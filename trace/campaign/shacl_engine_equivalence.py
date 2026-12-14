#!/usr/bin/env python3
"""Livrable A -- behavioural equivalence of the official CoPCA projection `SELECT ($this AS ?this)` and the local `SELECT $this`, executed.

Usage (run with -I, from a directory that contains no Python files):
  python3 -I shacl_engine_equivalence.py NSRAG_PACKAGE_DIR OFFICIAL_CONSTRAINTS_DIR LOCAL_NAME=LOCAL.ttl ... --out REPORT.json
  e.g. ... nsrag_v22 repo/Constraints FrenchRoyalty=FrenchRoyalty.ttl YAGO3-10=YAGO3-10.ttl DB100K=db100k.ttl --out SHACL_ENGINE_EQUIVALENCE_REPORT.json
OFFICIAL_CONSTRAINTS_DIR holds FrenchRoyalty/FrenchRoyalty.ttl, YAGO3-10/YAGO3-10.ttl, DB100K/db100k.ttl (the official SDM-TIB/CoPCA layout).

For every shape and every controlled case (positive: the intended pattern is present; negative: it is broken in one way), the focus nodes reported are
recorded for each (file variant x engine).  Engines: E1 = plain rdflib SPARQL of the shape's sh:select (what ShapeAuditor evaluates); E2 = nsrag ShapeAuditor.violations();
E3 = pySHACL 0.40-series (advanced=True).  E2 with free_this=True shows what a literally free `?this` does.  No equivalence is declared unless the observed sets are equal.
"""
import json, sys, hashlib, itertools, importlib.metadata as md
args = [a for a in sys.argv[1:]]
out = args[args.index("--out") + 1]; i = args.index("--out"); del args[i:i + 2]
pkg, off_dir, locals_ = args[0], args[1], dict(a.split("=", 1) for a in args[2:])
sys.path.insert(0, pkg)
import rdflib
from rdflib.namespace import RDF
from pyshacl import validate
from nsrag.constraints import ShapeAuditor, SH
OFF = {"FrenchRoyalty": "FrenchRoyalty/FrenchRoyalty.ttl", "YAGO3-10": "YAGO3-10/YAGO3-10.ttl", "DB100K": "DB100K/db100k.ttl"}
FR, YG, DB = "http://FrenchRoyalty.org/", "http://yago-knowledge.org/resource/", "http://db100k.org/"
def T(ns, *t): return tuple(ns + x for x in t)
# shape local name -> (namespace, [(case, triples, expected focus under the INTENDED ($this) reading)])
CASES = {
 "FatherWithChildConstraint": (FR, [("pos", [("x","child","c"),("c","mother","m"),("x","spouse","m")], ["x"]), ("neg_no_spouse", [("x","child","c"),("c","mother","m")], []), ("neg_other_spouse", [("x","child","c"),("c","mother","m"),("x","spouse","z")], [])]),
 "PoliticalCitizenshipShape": (YG, [("pos", [("x","isPoliticianOf","C"),("x","isCitizenOf","C")], ["x"]), ("neg_not_citizen", [("x","isPoliticianOf","C")], []), ("neg_other_country", [("x","isPoliticianOf","C"),("x","isCitizenOf","D")], [])]),
 "BirthplaceCitizenshipShape": (YG, [("pos", [("x","wasBornIn","v"),("v","isLocatedIn","C"),("x","isCitizenOf","C")], ["x"]), ("neg_not_citizen", [("x","wasBornIn","v"),("v","isLocatedIn","C")], []), ("neg_other_country", [("x","wasBornIn","v"),("v","isLocatedIn","C"),("x","isCitizenOf","D")], [])]),
 "AthleteCountryShape": (YG, [("pos", [("x","playsFor","t"),("t","isLocatedIn","C"),("x","isCitizenOf","C")], ["x"]), ("neg_not_citizen", [("x","playsFor","t"),("t","isLocatedIn","C")], []), ("neg_other_country", [("x","playsFor","t"),("t","isLocatedIn","C"),("x","isCitizenOf","D")], [])]),
 "PlayerShape": (YG, [("pos", [("x","playsFor","t"),("x","isAffiliatedTo","t")], ["x"]), ("neg_not_affiliated", [("x","playsFor","t")], []), ("neg_other_team", [("x","playsFor","t"),("x","isAffiliatedTo","u")], [])]),
 "MusicianBandShape": (DB, [("pos_no_reciprocal", [("x","associatedBand","b")], ["x"]), ("neg_reciprocal", [("x","associatedBand","b"),("b","associatedMusicalArtist","x")], [])]),
 "BirthPlaceCountryShape": (DB, [("pos_no_nationality", [("x","birthPlace","v"),("v","country","K")], ["x"]), ("neg_nationality", [("x","birthPlace","v"),("v","country","K"),("x","nationality","K")], [])]),
 "MusicGenreShape": (DB, [("pos_band_lacks_genre", [("x","genre","g"),("x","associatedBand","b")], ["x"]), ("neg_band_has_genre", [("x","genre","g"),("x","associatedBand","b"),("b","genre","g")], [])]),
 "TeamLeagueShape": (DB, [("pos_no_reciprocal", [("x","league","l")], ["x"]), ("neg_reciprocal", [("x","league","l"),("l","team","x")], [])]),
 "LocationTimeZoneShape": (DB, [("own_country_shares_tz", [("x","timeZone","z"),("K","timeZone","z"),("x","country","K")], ["x"]),
                                ("other_node_has_country_K_x_has_none", [("x","timeZone","z"),("K","timeZone","z"),("y","country","K")], []), ("no_country_at_all", [("x","timeZone","z"),("K","timeZone","z")], [])]),
 "LanguageRegionShape": (DB, [("pos_no_reciprocal", [("x","spokenIn","r")], ["x"]), ("neg_reciprocal", [("x","spokenIn","r"),("r","language","x")], [])]),
}
def build(ns, triples, target_classes):
    g = rdflib.Graph(); nodes = set()
    for s, p, o in triples:
        g.add((rdflib.URIRef(ns + "n_" + s), rdflib.URIRef(ns + p), rdflib.URIRef(ns + "n_" + o))); nodes |= {s, o}
    for n in nodes:
        for c in target_classes: g.add((rdflib.URIRef(ns + "n_" + n), RDF.type, c))
    return g
def local(u): return str(u).rsplit("n_", 1)[-1]
def shape_targets(sg, shape):
    return set(sg.objects(next(s for s in sg.subjects(RDF.type, SH.NodeShape) if str(s).endswith("/" + shape) or str(s).endswith("#" + shape)), SH.targetClass))
def e1(sg, g, shape):
    q = sg.value(sg.value(next(s for s in sg.subjects(RDF.type, SH.NodeShape) if str(s).endswith(shape)), SH.sparql), SH.select)
    try:
        ns = {k: v for k, v in sg.namespaces()}
        return sorted(local(r["this"]) for r in g.query(str(q), initNs=ns) if r["this"] is not None)
    except Exception as e: return "ERROR:" + type(e).__name__ + ":" + str(e)[:120]
def e2(sg, g, shape, free=False):
    try:
        a = ShapeAuditor(g, sg, free_this=free)
        return sorted(local(f) for sh, f in a.violations() if sh == shape)
    except Exception as e: return "ERROR:" + type(e).__name__ + ":" + str(e)[:120]
def e3(sg, g, shape):
    try:
        _, rg, _ = validate(g, shacl_graph=sg, advanced=True, inference="none")
        if not isinstance(rg, rdflib.Graph): return "REJECTED:" + str(getattr(rg, "message", rg))[:140]
        return sorted(local(rg.value(r, SH.focusNode)) for r in rg.subjects(RDF.type, SH.ValidationResult) if str(rg.value(r, SH.sourceShape)).endswith(shape))
    except Exception as e: return "ERROR:" + type(e).__name__ + ":" + str(e)[:140]
def sha(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
rep = {"versions": {k: md.version(k) for k in ("pyshacl", "rdflib")}, "kgs": {}, "summary": {}}
bad = []
for kg, lp in locals_.items():
    variants = {"official": rdflib.Graph().parse(f"{off_dir}/{OFF[kg]}"), "local": rdflib.Graph().parse(lp)}
    rep["kgs"][kg] = {"sha256": {"official": sha(f"{off_dir}/{OFF[kg]}"), "local": sha(lp)}, "shapes": {}}
    for shape in sorted({str(s).rsplit("/", 1)[-1] for s in variants["local"].subjects(RDF.type, SH.NodeShape)}):
        ns, cases = CASES[shape]; rows = []
        for case, tr, expected in cases:
            row = {"case": case, "expected_intended_reading": expected, "observed": {}}
            for var, sg in variants.items():
                g = build(ns, tr, shape_targets(sg, shape))
                row["observed"][var] = {"E1_rdflib_sparql": e1(sg, g, shape), "E2_ShapeAuditor": e2(sg, g, shape), "E2_ShapeAuditor_free_this": e2(sg, g, shape, True), "E3_pySHACL": e3(sg, g, shape)}
            o = row["observed"]
            row["official_equals_local_per_engine"] = {e: o["official"][e] == o["local"][e] for e in o["local"]}
            row["local_matches_expected"] = {e: o["local"][e] == expected for e in ("E1_rdflib_sparql", "E2_ShapeAuditor", "E3_pySHACL")}
            rows.append(row)
        rep["kgs"][kg]["shapes"][shape] = rows
# summary
summ = {"engine_comparisons": {}, "findings": []}
for kg, d in rep["kgs"].items():
    for shape, rows in d["shapes"].items():
        for r in rows:
            for e, eq in r["official_equals_local_per_engine"].items():
                s = summ["engine_comparisons"].setdefault(e, {"cases": 0, "official_equals_local": 0, "official_errors_or_rejected": 0})
                s["cases"] += 1; s["official_equals_local"] += bool(eq); off = r["observed"]["official"][e]; s["official_errors_or_rejected"] += isinstance(off, str)
            for e, ok in r["local_matches_expected"].items():
                if not ok: summ["findings"].append({"kg": kg, "shape": shape, "case": r["case"], "engine": e, "observed_local": r["observed"]["local"][e], "expected_intended": r["expected_intended_reading"]})
rep["summary"] = summ
json.dump(rep, open(out, "w"), indent=1, ensure_ascii=False)
print(json.dumps(summ, indent=1, ensure_ascii=False))
