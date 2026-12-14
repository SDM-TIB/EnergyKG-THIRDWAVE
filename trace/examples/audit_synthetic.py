#!/usr/bin/env python3
"""Shape audit on the synthetic benchmarks of VANILLA (SynthLC, SGKG): is a violation a signal of error, of truth, or nothing?

True facts = a random sample of facts whose relation appears in a shape, REMOVED from the graph and re-added one at a time (does adding the TRUE fact create a violation?).
Negatives = same subject and relation, another object of that relation, not true in the graph (`make_negatives`).  One removed fact per subject keeps the removals independent.
    python3 examples/audit_synthetic.py <KG.nt> <shapes.ttl> [n_true] [seed] [object|subject|both]
"""
import random, sys
from pathlib import Path
import numpy as np, rdflib
from scipy.stats import fisher_exact
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nsrag.constraints import ShapeAuditor, make_negatives, shape_relations
from nsrag.kg import Graph, read_triples

nt, ttl = sys.argv[1], sys.argv[2]; n_true = int(sys.argv[3]) if len(sys.argv) > 3 else 400; seed = int(sys.argv[4]) if len(sys.argv) > 4 else 42; mode = sys.argv[5] if len(sys.argv) > 5 else "object"
G = Graph(read_triples(nt))
data = rdflib.Graph(); data.parse(nt, format="nt"); sh = rdflib.Graph(); sh.parse(ttl, format="turtle")
rels = shape_relations(sh)
pool = sorted(f for f in G.facts if f[1] in rels and f[1] != "type")
rng = random.Random(seed); rng.shuffle(pool)
true, used = [], set()
for f in pool:                                           # at most one removed fact per subject: independent removals
    if f[0] not in used:
        true.append(f); used.add(f[0])
    if len(true) >= n_true: break
neg = make_negatives(G, true, 3, seed, corrupt=mode)
au = ShapeAuditor(data, sh, removed=set(true))
st = lambda f: au.status(f)["status"]
vt = np.array([st(f) == "invalid" for f in true]); vn = np.array([st(f) == "invalid" for f in neg])
print(f"[corruption : {mode}] {Path(nt).name}: {len(G):,} triples ; shape relations {sorted(rels)} ; {len(true)} true facts, {len(neg)} negatives ; unresolved: {sum(st(f)=='unresolved' for f in true+neg)}")
a, b = int(vt.sum()), int(vn.sum()); nt_, nn = len(vt), len(vn)
lr = ((b + .5) / (nn + 1)) / ((a + .5) / (nt_ + 1)); se = np.sqrt(1 / (b + .5) - 1 / (nn + 1) + 1 / (a + .5) - 1 / (nt_ + 1))
lo, hi = lr * np.exp(-1.96 * se), lr * np.exp(1.96 * se); p = fisher_exact([[a, nt_ - a], [b, nn - b]])[1]
verdict = "useful (violation signals an error)" if lo > 1 else "inverted (violation signals a TRUE fact)" if hi < 1 else "non-discriminating"
print(f"any shape: P(violation | true) = {a}/{nt_} = {a/nt_:.3f} ; P(violation | negative) = {b}/{nn} = {b/nn:.3f} ; LR = {lr:.2f} [{lo:.2f}, {hi:.2f}] ; Fisher p = {p:.3g} -> {verdict}")
T = au.audit(true, neg)
T = T[(T.violating_true + T.violating_negative) > 0].sort_values("violating_negative", ascending=False)
print(f"{len(T)} shapes with at least one violation (of {len(au.queries)}); verdicts: {T.verdict.value_counts().to_dict()}")
