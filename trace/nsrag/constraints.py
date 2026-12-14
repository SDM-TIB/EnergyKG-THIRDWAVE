"""SHACL: static violations V(G), differential (induced) violations dV(c) = V(G + c) - V(G) by a delta rule, and the shape audit.

Three different objects must never be conflated (a lesson of the DB100K / FrenchRoyalty study):
  1. the CoPCA partition      : entities that ALREADY violate a shape in the (complete) graph used to compute PCA_valid / PCA_invalid;
  2. static SHACL  V(G)       : violations present in a given graph;
  3. differential  dV(c)      : NEW violations caused by adding the candidate c to G  (what a gate or an annotation should use).
A violation is a *match* of the SPARQL pattern of the shape. Whether a match signals an error depends on the semantics of the shape:
`ShapeAuditor.audit` measures P(violation | true fact) and P(violation | negative) before a shape is allowed to act as a filter.
"""
from __future__ import annotations

import re
from collections import defaultdict

import numpy as np
import pandas as pd
import rdflib
from pyshacl import validate
from scipy.stats import fisher_exact

from .kg import Graph, local_name

SH = rdflib.Namespace("http://www.w3.org/ns/shacl#")


def shape_relations(shapes: rdflib.Graph) -> set[str]:
    """Local names of the relations mentioned in the SPARQL patterns of the shapes (only facts on these relations can change a violation)."""
    rels = set()
    for q in shapes.objects(None, SH.select):
        rels |= {m for m in re.findall(r"<[^>]*[/#](\w+)>|\b\w+:(\w+)\b", str(q)) for m in m if m}
    return {r for r in rels if r and r[0].islower()}


TOK = r'(?:\$this|\?\w+|<[^>]+>|[\w-]+:[\w-]+|"[^"]*")'


def parse_patterns(select: str, ns: dict) -> list[tuple]:
    """Triple patterns (subject token, predicate local name, object token) of a SELECT, including those inside FILTER [NOT] EXISTS blocks.
    Returns [] if the query cannot be read as a plain conjunction of triple patterns (the caller then falls back to whole-graph evaluation)."""
    if "{" not in select:
        return []
    body = select.split("{", 1)[1]
    body = re.sub(r"FILTER\s+(?:NOT\s+)?EXISTS", " ", body, flags=re.I)
    body = re.sub(r"[{}]", " ", body)
    body = re.sub(r"\s\.(?=\s|$)", " ", body)
    if re.search(r"\b(UNION|OPTIONAL|MINUS|BIND|VALUES)\b|FILTER\s*\(", body, flags=re.I):
        return []
    pats = []
    for m in re.finditer(rf"({TOK})\s+({TOK})\s+({TOK})", body):
        sub, pred, obj = m.groups()
        if pred.startswith("<"):
            pl = local_name(pred)
        elif ":" in pred and pred.split(":")[0] in ns:
            pl = local_name(str(ns[pred.split(":")[0]]) + pred.split(":", 1)[1])
        else:
            return []
        pats.append((sub, pl, obj))
    return pats


class ShapeAuditor:
    """Validation of SPARQL-based shapes (`sh:select`) on an RDF graph, with exact differential (induced) violations.

    A violation of a `sh:select` shape is a solution of its SELECT for a focus node that is a target of the shape.  Evaluating the SELECT directly in
    SPARQL gives exactly the pySHACL result for these shapes (tested) and is hundreds of times cheaper on FrenchRoyalty (0.05 s against ~14 s).
    `delta_new` applies the semi-naive delta rule: a violation that APPEARS when c = (s, p, o) is added is a new match that uses c in one of the
    triple patterns (including those inside FILTER EXISTS), so only those patterns are seeded with (s, o) and the focus nodes found are compared with
    their state before.  References kept for tests and audits: `violations_pyshacl`, `delta_new_full` (pySHACL on all targets) and
    `delta_new_endpoints` (pySHACL restricted to {subject, object} of the candidate, which is what the v20 pipeline does).
    """

    def __init__(self, data: rdflib.Graph, shapes: rdflib.Graph, removed=(), canon=None, free_this: bool = False):
        self.shapes = shapes
        self.free_this = free_this     # evaluate a `?this` (free variable) inside FILTER EXISTS as a variable NOT tied to the focus node (see `compare-partitions --free-this`)
        # `canon` (nsrag.kg.Canon): the same canonical names as the Graph built with it (colliding IRIs kept apart); default: local names
        self._ent = (lambda t: canon.ent(str(t))) if canon is not None else local_name
        self._rel = (lambda t: canon.rel(str(t))) if canon is not None else local_name
        removed = set(map(tuple, removed))
        self.rdf = rdflib.Graph()
        self.term, self.by_node = {}, defaultdict(list)
        for s, p, o in data:
            key = (self._ent(s), self._rel(p), self._ent(o))
            for n, t in zip(key, (s, p, o)):
                self.term.setdefault(n, t)
            if key in removed:
                continue
            self.rdf.add((s, p, o))
        self._base = None
        self._memo: dict = {}
        self.ns = {k: v for k, v in shapes.namespaces()}
        self.queries = {}
        for shape in shapes.subjects(rdflib.RDF.type, SH.NodeShape):
            for node in shapes.objects(shape, SH.sparql):
                q = shapes.value(node, SH.select)
                if q is not None:
                    self.queries[local_name(shape)] = re.sub(r"\?this\b", "?_this_free", str(q)) if free_this else str(q)
        self.patterns = {k: parse_patterns(q, self.ns) for k, q in self.queries.items()}
        # TARGETS PER SHAPE.  A focus node must be a target of THE shape it is reported for (a union over all shapes would report, for a shape that targets
        # dbo:SportsTeam, the nodes that merely belong to the class targeted by another shape: DB100K TeamLeagueShape, 2,647 spurious violations).
        self.shape_targets = {}
        for shape in shapes.subjects(rdflib.RDF.type, SH.NodeShape):
            classes = set(shapes.objects(shape, SH.targetClass))
            self.shape_targets[local_name(shape)] = ({self._ent(s) for c in classes for s in self.rdf.subjects(rdflib.RDF.type, c)} if classes else None)
        self.targets = None if all(v is None for v in self.shape_targets.values()) else set().union(*[v for v in self.shape_targets.values() if v is not None])   # union: kept for information only

    def _is_target(self, shape: str, node: str) -> bool:
        t = self.shape_targets.get(shape)
        return t is None or node in t

    # ------------------------------------------------------------------ static
    def _select(self, shape: str, init: dict | None = None) -> set:
        res = self.rdf.query(self.queries[shape], initNs=self.ns, initBindings=init or {})
        return {self._ent(row["this"]) for row in res if row["this"] is not None}

    def violations(self) -> set:
        """V(G) = {(shape, focus)}: solutions of each shape's SELECT whose focus node is a target (cached)."""
        if self._base is None:
            self._base = {(sh, f) for sh in self.queries for f in self._select(sh) if self._is_target(sh, f)}
        return self._base

    def violating_entities(self) -> set:
        """Entities that violate at least one shape on this graph (compute it on G_I: no information about removed facts)."""
        return {f for _, f in self.violations()}

    @staticmethod
    def _violations_pyshacl(data: rdflib.Graph, shapes: rdflib.Graph, focus=None) -> set:
        kw = {} if focus is None else {"focus_nodes": list(focus)}
        _, rg, _ = validate(data, shacl_graph=shapes, advanced=True, inference="none", **kw)
        if not isinstance(rg, rdflib.Graph):
            raise ValueError("pySHACL rejected the shapes graph (" + str(getattr(rg, "message", rg))[:300] + "). The official CoPCA / VANILLA files project "
                             "`SELECT ($this AS ?this)`, which pySHACL refuses: rewrite it as `SELECT $this` for the pySHACL reference functions "
                             "(ShapeAuditor.violations / delta_new work with both forms).")
        return {(local_name(rg.value(r, SH.sourceShape)), local_name(rg.value(r, SH.focusNode))) for r in rg.subjects(rdflib.RDF.type, SH.ValidationResult)}

    def violations_pyshacl(self) -> set:
        """Reference: V(G) computed by pySHACL on all targets (slow, cached)."""
        if getattr(self, "_base_py", None) is None:
            self._base_py = self._violations_pyshacl(self.rdf, self.shapes)
        return self._base_py

    # ------------------------------------------------------------------ differential
    def _triple(self, fact):
        t = tuple(self.term.get(x) for x in fact)
        return t if all(x is not None for x in t) else None

    def _slot(self, tok: str, value: str, init: dict):
        """Bind a pattern slot to a value; False if the slot is a constant that differs or a variable already bound to something else."""
        if tok.startswith("?") or tok == "$this":
            name = "this" if tok == "$this" else tok[1:]
            if name in init and local_name(init[name]) != value:
                return False
            init[name] = self.term[value]
            return True
        if tok.startswith("<"):
            return local_name(tok) == value
        if ":" in tok and tok.split(":")[0] in self.ns:
            return local_name(str(self.ns[tok.split(":")[0]]) + tok.split(":", 1)[1]) == value
        return False

    def delta_new(self, fact) -> dict:
        """New violations caused by adding `fact` (exact; semi-naive delta rule)."""
        t = self._triple(fact)
        if t is None:
            return {"status": "unresolved", "new": []}
        if t in self.rdf:
            return {"status": "valid", "new": []}
        s, p, o = fact
        new = set()
        base = self.violations()                      # computed BEFORE the triple is added (a lazily computed baseline would include the candidate)
        self.rdf.add(t)
        try:
            for shape, pats in self.patterns.items():
                if not pats:                                                       # unreadable query: whole-graph difference
                    after = {f for f in self._select(shape) if self._is_target(shape, f)}
                    new |= {(shape, f) for f in after if (shape, f) not in base}
                    continue
                for sub, pl, obj in pats:
                    if pl != p:
                        continue
                    init: dict = {}
                    if not (self._slot(sub, s, init) and self._slot(obj, o, init)):
                        continue
                    for f in self._select(shape, init):
                        if self._is_target(shape, f) and (shape, f) not in base:
                            new.add((shape, f))
        finally:
            self.rdf.remove(t)
        return {"status": "invalid" if new else "valid", "new": sorted(new)}

    def delta_new_full(self, fact) -> dict:
        """Reference: pySHACL on ALL targets before and after adding the fact (slow; the tests compare `delta_new` with it)."""
        t = self._triple(fact)
        if t is None:
            return {"status": "unresolved", "new": []}
        if t in self.rdf:
            return {"status": "valid", "new": []}
        base = self.violations_pyshacl()
        self.rdf.add(t)
        try:
            after = self._violations_pyshacl(self.rdf, self.shapes)
        finally:
            self.rdf.remove(t)
        new = sorted(after - base)
        return {"status": "invalid" if new else "valid", "new": new}

    def delta_new_endpoints(self, fact) -> dict:
        """What the v20 pipeline does: pySHACL restricted to the candidate's own endpoints {subject, object} as focus nodes.  It misses a violation
        whenever the focus node is a third entity (e.g. a `mother` fact that makes the FATHER violate).  Kept to measure that gap."""
        t = self._triple(fact)
        if t is None:
            return {"status": "unresolved", "new": []}
        if t in self.rdf:
            return {"status": "valid", "new": []}
        focus = [self.term[n] for n in (fact[0], fact[2]) if self.targets is None or n in self.targets]    # reference only: v20 restricts to the endpoints
        if not focus:
            return {"status": "valid", "new": []}
        before = self._violations_pyshacl(self.rdf, self.shapes, focus)
        self.rdf.add(t)
        try:
            after = self._violations_pyshacl(self.rdf, self.shapes, focus)
        finally:
            self.rdf.remove(t)
        new = sorted(after - before)
        return {"status": "invalid" if new else "valid", "new": new}

    def status(self, fact) -> dict:
        key = tuple(fact)
        if key not in self._memo:
            self._memo[key] = self.delta_new(fact)
        return self._memo[key]

    # ------------------------------------------------------------------ audit
    def audit(self, true_facts, negative_facts) -> pd.DataFrame:
        """Per shape: P(violation | true), P(violation | negative), likelihood ratio LR = P(v|neg) / P(v|true) with a 95% CI, Fisher p, verdict.
        Verdicts: 'useful' (LR CI > 1: violation signals an error), 'inverted' (LR CI < 1: violation signals a TRUE fact), else 'non-discriminating'."""
        rels = shape_relations(self.shapes)
        T = [f for f in true_facts if f[1] in rels]
        N = [f for f in negative_facts if f[1] in rels]
        vt = {f: {sh for sh, _ in self.status(f)["new"]} for f in T}
        vn = {f: {sh for sh, _ in self.status(f)["new"]} for f in N}
        shapes = sorted({sh for v in list(vt.values()) + list(vn.values()) for sh in v} | {local_name(s) for s in self.shapes.subjects(rdflib.RDF.type, SH.NodeShape)})
        rows = []
        for sh in shapes:
            # PER-SHAPE relations: a fact whose relation does not occur in the shape cannot violate it, and counting it only dilutes P(violation) and the power
            rs = {pl for _, pl, _ in self.patterns.get(sh, [])} or rels
            Ts = [f for f in T if f[1] in rs]; Ns = [f for f in N if f[1] in rs]
            a, b = sum(sh in vt[f] for f in Ts), sum(sh in vn[f] for f in Ns)
            nt, nn = len(Ts), len(Ns)
            pt, pn = a / nt if nt else np.nan, b / nn if nn else np.nan
            a2, b2 = a + 0.5, b + 0.5                                              # Haldane-Anscombe correction
            lr = (b2 / (nn + 1)) / (a2 / (nt + 1)) if nt and nn else np.nan
            se = np.sqrt(1 / b2 - 1 / (nn + 1) + 1 / a2 - 1 / (nt + 1)) if nt and nn else np.nan
            lo, hi = (lr * np.exp(-1.96 * se), lr * np.exp(1.96 * se)) if nt and nn else (np.nan, np.nan)
            p = fisher_exact([[a, nt - a], [b, nn - b]])[1] if nt and nn else np.nan
            verdict = "useful" if lo > 1 else "inverted" if hi < 1 else "non-discriminating"
            rows.append({"shape": sh, "n_true_in_shape": nt, "violating_true": a, "P_viol_true": pt, "n_negative_in_shape": nn, "violating_negative": b,
                         "P_viol_negative": pn, "LR": lr, "LR_lo": lo, "LR_hi": hi, "fisher_p": p, "verdict": verdict})
        return pd.DataFrame(rows)


def make_negatives(g_complete: Graph, true_facts, per_fact: int = 3, seed: int = 42, functional_only: bool = False, corrupt: str = "object") -> list[tuple]:
    """Negatives for the shape audit.  corrupt='object': same subject and relation, another object of that relation (type-consistent proxy), not true in the complete graph;
    corrupt='subject': same relation and object, another subject of that relation; corrupt='both': half of each.

    WHY TWO MODES.  A shape whose pattern depends only on the SUBJECT (e.g. 'has a successor and nobody has it as predecessor') gives a true fact and its object-corrupted negative the same
    status by construction, so the audit reads 'non-discriminating' whatever the shape is worth (SGKG: 0.497 against 0.497).  Report the verdict under both corruptions.
    `functional_only` keeps relations with ~one object per subject (negatives then CONTRADICT a known fact: hard negatives)."""
    import random
    objs, subs = defaultdict(set), defaultdict(set)
    per_subj = defaultdict(lambda: defaultdict(int))
    for s, r, o in g_complete.facts:
        objs[r].add(o); subs[r].add(s); per_subj[r][s] += 1
    func = {r for r, d in per_subj.items() if np.mean([c == 1 for c in d.values()]) >= 0.95}
    out = []
    for f in sorted(true_facts):
        if functional_only and f[1] not in func:
            continue
        rng = random.Random("|".join(f))
        modes = ["object"] * per_fact if corrupt == "object" else ["subject"] * per_fact if corrupt == "subject" else [("object", "subject")[k % 2] for k in range(per_fact)]
        for m in modes:
            if m == "object":
                pool = sorted(objs[f[1]] - g_complete.sp[(f[0], f[1])] - {f[2]})
                if pool: out.append((f[0], f[1], rng.choice(pool)))
            else:
                pool = sorted(subs[f[1]] - g_complete.po[(f[1], f[2])] - {f[0]})
                if pool: out.append((rng.choice(pool), f[1], f[2]))
    return sorted(set(out))
