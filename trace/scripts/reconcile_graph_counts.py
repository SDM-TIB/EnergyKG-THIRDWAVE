#!/usr/bin/env python3
"""Reconcile the triple counts of a frozen N-Triples graph at two levels.

Level IRI   : distinct RDF triples (whitespace-normalised N-Triples lines).
Level local : the same triples after reducing every IRI to its local name
              (text after the last '/' or '#'), as done by the provenance
              record of the pipeline (field canonical_triples).

For each level the script prints: distinct triples, rdf:type triples,
triples whose object is a literal, other non-type triples (entity-valued
facts), and the number of triples that merge when IRIs are reduced.

Usage: python3 -I reconcile_graph_counts.py GRAPH.nt [GRAPH.nt ...]
Read-only. Memory: about 1 GB per million triples.
"""
import hashlib
import re
import sys

RDF_TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
TERM = re.compile(r'\s*(<[^>]*>|_:\S+|"(?:[^"\\]|\\.)*"(?:@[A-Za-z0-9-]+|\^\^<[^>]*>)?)')


def parse(line):
    terms, pos = [], 0
    for _ in range(3):
        m = TERM.match(line, pos)
        if not m:
            return None
        terms.append(m.group(1))
        pos = m.end()
    if not line[pos:].strip().startswith("."):
        return None
    return tuple(terms)


def local(term):
    if term.startswith("<"):
        iri = term[1:-1]
        return "<" + re.split(r"[/#]", iri)[-1] + ">"
    return term


def summary(triples):
    n_type = sum(1 for s, p, o in triples if p in (f"<{RDF_TYPE}>", "<type>"))
    n_lit = sum(1 for s, p, o in triples if o.startswith('"') and p not in (f"<{RDF_TYPE}>", "<type>"))
    return len(triples), n_type, n_lit, len(triples) - n_type - n_lit


def main(paths):
    for path in paths:
        h, lines, bad = hashlib.sha256(), 0, 0
        iri = set()
        with open(path, "rb") as f:
            for raw in f:
                h.update(raw)
                lines += 1
                s = raw.decode("utf-8", "replace").strip()
                if not s or s.startswith("#"):
                    continue
                t = parse(s)
                if t is None:
                    bad += 1
                    continue
                iri.add(t)
        loc = {tuple(local(x) for x in t) for t in iri}
        a, b = summary(iri), summary(loc)
        print(f"{path}\n  sha256={h.hexdigest()} lines={lines} unparsed={bad}")
        print("  level  distinct  rdf:type  literal_object  entity_valued")
        print(f"  IRI    {a[0]:>8}  {a[1]:>8}  {a[2]:>14}  {a[3]:>13}")
        print(f"  local  {b[0]:>8}  {b[1]:>8}  {b[2]:>14}  {b[3]:>13}")
        print(f"  merged by local names: distinct {a[0]-b[0]}, rdf:type {a[1]-b[1]}, entity_valued {a[3]-b[3]}")


if __name__ == "__main__":
    if len(sys.argv) < 2:
        sys.exit(__doc__)
    main(sys.argv[1:])
