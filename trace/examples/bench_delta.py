#!/usr/bin/env python3
"""Scalability of the differential constraint check on synthetic family graphs (FrenchRoyalty-like shape).

For each size: build time, V(G) by direct SPARQL, per-candidate latency of the delta rule (`delta_new`), and, while it is affordable, the baselines:
pySHACL on all targets (`violations_pyshacl`, `delta_new_full`) and pySHACL restricted to {subject, object} (`delta_new_endpoints`, the v20 approach).
The graphs are SYNTHETIC (uniform random child / mother / spouse facts, about 5 triples per person): they show the scaling of the algorithms, not the
behaviour on a real knowledge graph.   python examples/bench_delta.py 2000 10000 40000 150000
"""
import random
import statistics as st
import sys
import time
from pathlib import Path

import rdflib

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nsrag.constraints import ShapeAuditor  # noqa: E402

NS = "http://t.org/"
TYPE = rdflib.RDF.type
SHAPE = f"""@prefix ex: <{NS}> . @prefix exS: <{NS}shapes/> . @prefix sh: <http://www.w3.org/ns/shacl#> .
exS:FatherWithChild a sh:NodeShape ; sh:sparql [ sh:select \"\"\"
 SELECT $this WHERE {{ $this <{NS}child> ?child . ?child <{NS}mother> ?mother . FILTER EXISTS {{ $this <{NS}spouse> ?mother . }} }}
\"\"\" ] ; sh:targetClass ex:Person ."""


def build(n, seed=1):
    rng = random.Random(seed)
    g = rdflib.Graph()
    U = lambda x: rdflib.URIRef(NS + x)
    P = [U(f"x{i}") for i in range(n)]
    for p in P:
        g.add((p, TYPE, U("Person")))
    for r, k in (("child", 1.6), ("mother", 1.0), ("spouse", 0.6)):
        for _ in range(int(n * k)):
            a, b = rng.sample(P, 2); g.add((a, U(r), b))
    return g, P, U, rng


def pct(x, q):
    x = sorted(x); return x[min(len(x) - 1, int(q * len(x)))]


def main(sizes):
    shapes = rdflib.Graph(); shapes.parse(data=SHAPE, format="turtle")
    print(f"{'persons':>8s} {'triples':>9s} {'build s':>8s} {'V(G) sparql s':>14s} {'V(G) pyshacl s':>15s} | {'delta ms (mean / p95)':>22s} | {'endpoints-pyshacl ms':>21s} | {'full-pyshacl s/cand':>20s} | invalid/200")
    for n in sizes:
        t = time.time(); g, P, U, rng = build(n); au = ShapeAuditor(g, shapes); tb = time.time() - t
        t = time.time(); v = au.violations(); tv = time.time() - t
        tp = float("nan")
        if n <= 12000:
            t = time.time(); vp = au.violations_pyshacl(); tp = time.time() - t; assert vp == v
        cands = []
        while len(cands) < 200:
            c = (f"x{rng.randrange(n)}", rng.choice(["child", "mother", "spouse"]), f"x{rng.randrange(n)}")
            if c[0] != c[2]: cands.append(c)
        lat = []
        for c in cands:
            t = time.time(); au.delta_new(c); lat.append((time.time() - t) * 1000)
        inv = sum(au.delta_new(c)["status"] == "invalid" for c in cands)
        # candidates that really CREATE a violation for a third entity: (c, mother, m) where f has child c and spouse m
        have = {}
        for a_, b_, c_ in g.triples((None, None, None)):
            k = str(b_).rsplit("/", 1)[-1]
            if k in ("child", "spouse"):
                have.setdefault(str(a_).rsplit("/", 1)[-1], {}).setdefault(k, []).append(str(c_).rsplit("/", 1)[-1])
        creating = []
        for f_, d_ in have.items():
            for c_ in d_.get("child", [])[:1]:
                for m_ in d_.get("spouse", [])[:1]:
                    if c_ != m_ and (U(c_), U("mother"), U(m_)) not in g and f_ not in au.violating_entities():
                        creating.append((c_, "mother", m_))
            if len(creating) >= 50:
                break
        lat2 = []
        for c in creating:
            t = time.time(); au.delta_new(c); lat2.append((time.time() - t) * 1000)
        found = sum(au.delta_new(c)["status"] == "invalid" for c in creating)
        found_ep = sum(au.delta_new_endpoints(c)["status"] == "invalid" for c in creating[:10]) if n <= 40000 else float("nan")
        ep = float("nan")
        if n <= 40000:
            t = time.time(); [au.delta_new_endpoints(c) for c in cands[:15]]; ep = (time.time() - t) / 15 * 1000
        full = float("nan")
        if n <= 2000:
            t = time.time(); [au.delta_new_full(c) for c in cands[:5]]; full = (time.time() - t) / 5
        print(f"{n:8d} {len(g):9d} {tb:8.1f} {tv:14.2f} {tp:15.1f} | {st.mean(lat):9.2f} / {pct(lat, .95):9.2f} | {ep:21.0f} | {full:20.1f} | {inv:3d}", flush=True)
        if creating:
            print(f"         {len(creating)} candidates that CREATE a violation for a third entity: delta rule finds {found}/{len(creating)} ({st.mean(lat2):.2f} ms mean, p95 {pct(lat2, .95):.2f}); "
                  f"endpoints-pyshacl (v20 approach) finds {found_ep} of the first 10", flush=True)


if __name__ == "__main__":
    main([int(x) for x in sys.argv[1:]] or [2000, 10000, 40000])
