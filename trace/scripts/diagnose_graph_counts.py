#!/usr/bin/env python3
"""Derive the graph counts (D_ref, G+, D_ref minus G+) with the pipeline's own code, and decompose
« D_ref minus G+ ».

D_ref  : distinct RDF triples of the .nt file (full IRIs, whitespace-normalised).
G+     : triples of the pipeline graph (trace/nsrag/kg.py, read_triples: IRIs reduced by
         local_name) whose relation is not "type"; this is the field
         canonical_triples_without_type of the provenance record (trace/nsrag/manifest.py).
D_ref minus G+ is split into:
  A  triples whose predicate is rdf:type;
  B  triples whose predicate is another IRI with local name "type";
  C  entity-valued triples that collapse onto another one once IRIs are reduced to local
     names (C = number of such triples minus number of their images).
A + B + C = D_ref - G+ is asserted.

Usage (from the root of the kit):
  python3 -I trace/scripts/diagnose_graph_counts.py GRAPH.nt [GRAPH.nt ...]
Read-only.
"""
import collections
import hashlib
import sys
from pathlib import Path

KIT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(KIT))  # KIT is trace/
from nsrag.kg import local_name, read_triples  # noqa: E402

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"


def rows(path):
    """Same tokenisation as read_triples for .nt files, before local names."""
    out, h, n = set(), hashlib.sha256(), 0
    with open(path, "rb") as f:
        for raw in f:
            h.update(raw)
            n += 1
            line = raw.decode("utf-8", "replace").strip()
            if not line or line.startswith("#"):
                continue
            p = line.rstrip(".").strip().split(None, 2)
            if len(p) == 3:
                out.add(tuple(x.strip().rstrip(".").strip() for x in p))
    return out, h.hexdigest(), n


def main(paths):
    for path in paths:
        iri, sha, n = rows(path)
        pipe = read_triples(path)
        g_plus = sum(1 for _, r, _ in pipe if r != "type")
        a = [t for t in iri if t[1].strip("<>") == RDF_TYPE]
        b = [t for t in iri if t[1].strip("<>") != RDF_TYPE and local_name(t[1]) == "type"]
        c_rows = [t for t in iri if local_name(t[1]) != "type"]
        images = collections.defaultdict(list)
        for s, r, o in c_rows:
            images[(local_name(s), local_name(r), local_name(o))].append((s, r, o))
        c = len(c_rows) - len(images)
        assert len(images) == g_plus, (len(images), g_plus)
        assert len(a) + len(b) + c == len(iri) - g_plus
        print(f"{path}\n  sha256={sha} lines={n}")
        print(f"  D_ref={len(iri)}  pipeline canonical={len(pipe)}  G+={g_plus}  D_ref-G+={len(iri) - g_plus}")
        print(f"  A rdf:type={len(a)}  B other 'type' predicates={len(b)}  C merged by local names={c}")
        if b:
            print("  B predicates:", sorted({t[1] for t in b})[:5])
        groups = [v for v in images.values() if len(v) > 1]
        print(f"  C: {len(groups)} groups; first examples:")
        for v in groups[:3]:
            for t in v:
                print("    ", " ".join(t))
            print("     --")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
