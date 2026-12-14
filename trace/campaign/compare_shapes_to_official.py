#!/usr/bin/env python3
"""Compares local SHACL files with the official CoPCA files (same commit recorded), without modifying anything.
Reports, per graph: full SHA-256 of both files, exact identity, RDF isomorphism (raw and after newline normalisation), and a per-shape comparison of
(target, other properties, SELECT projection, WHERE body with whitespace collapsed).  A projection-syntax difference alone (SELECT ($this AS ?this) vs SELECT $this) is reported separately.
Usage: python3 -I compare_shapes_to_official.py OFFICIAL_REPO_DIR OUT.json NAME=LOCAL.ttl [NAME=LOCAL.ttl ...]    NAME in FrenchRoyalty, YAGO3-10, DB100K
Official files are read from OFFICIAL_REPO_DIR/Constraints/<NAME>/<file>.ttl ; the commit is read with `git rev-parse HEAD` if the directory is a git checkout."""
import hashlib, json, re, subprocess, sys
from pathlib import Path
import rdflib
from rdflib.compare import to_isomorphic
SH = rdflib.Namespace("http://www.w3.org/ns/shacl#")
OFFICIAL_FILE = {"FrenchRoyalty": "FrenchRoyalty.ttl", "YAGO3-10": "YAGO3-10.ttl", "DB100K": "db100k.ttl"}

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()
def parse(p, normalise): 
    t = Path(p).read_text(encoding="utf-8"); t = t.replace("\r\n", "\n") if normalise else t
    return rdflib.Graph().parse(data=t, format="turtle")
def shapes(p):
    g = parse(p, True); out = {}
    for s in g.subjects(rdflib.RDF.type, SH.NodeShape):
        sel = [str(x) for sp in g.objects(s, SH.sparql) for x in g.objects(sp, SH.select)]
        head, body = (re.sub(r"\s+", " ", sel[0].split("WHERE", 1)[0]).strip(), re.sub(r"\s+", " ", sel[0].split("WHERE", 1)[1]).strip()) if sel else (None, None)
        other = sorted((str(a), str(b)) for a, b in g.predicate_objects(s) if a not in (SH.sparql, rdflib.RDF.type))
        out[str(s).split("/")[-1]] = {"select_projection": head, "where": body, "target_and_other": other}
    return out

def main():
    repo, out = Path(sys.argv[1]), sys.argv[2]
    try: commit = subprocess.run(["git", "-C", str(repo), "rev-parse", "HEAD"], capture_output=True, text=True, check=True).stdout.strip()
    except Exception: commit = None
    rep = {"official_repo": "https://github.com/SDM-TIB/CoPCA", "official_commit": commit, "graphs": {}}
    for arg in sys.argv[3:]:
        name, local = arg.split("=", 1); off = repo / "Constraints" / name / OFFICIAL_FILE[name]
        a, b = shapes(off), shapes(local)
        per = {}
        for n in sorted(set(a) | set(b)):
            x, y = a.get(n), b.get(n)
            per[n] = {"in_official": x is not None, "in_local": y is not None,
                      "where_identical": bool(x and y and x["where"] == y["where"]), "target_and_other_identical": bool(x and y and x["target_and_other"] == y["target_and_other"]),
                      "projection_official": x and x["select_projection"], "projection_local": y and y["select_projection"]}
        rep["graphs"][name] = {"official_path": str(off), "local_path": str(local), "sha256_official": sha(off), "sha256_local": sha(local), "byte_identical": sha(off) == sha(local),
            "rdf_isomorphic_raw": to_isomorphic(parse(off, False)) == to_isomorphic(parse(local, False)), "rdf_isomorphic_after_newline_normalisation": to_isomorphic(parse(off, True)) == to_isomorphic(parse(local, True)),
            "n_shapes_official": len(a), "n_shapes_local": len(b), "shapes": per,
            "semantically_equivalent_where_and_targets": all(v["where_identical"] and v["target_and_other_identical"] for v in per.values()) and len(a) == len(b)}
    Path(out).write_text(json.dumps(rep, indent=1), encoding="utf-8")
    for g, r in rep["graphs"].items(): print(g, "byte_identical", r["byte_identical"], "| RDF isomorphic (newline-normalised)", r["rdf_isomorphic_after_newline_normalisation"], "| WHERE+targets equivalent", r["semantically_equivalent_where_and_targets"], "| sha local", r["sha256_local"][:12])

main()
