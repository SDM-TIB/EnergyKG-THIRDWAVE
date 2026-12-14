"""Level S (no LLM): candidate generation from rules on the INCOMPLETE graph, rule-selection / scoring policies, filtered ranking metrics.

Leakage rules enforced by construction
  * candidates are derived from G_I only (the removed head is derivable if a rule derives it: no anti-leakage guard is needed);
  * the complete graph is used ONLY to know which other answers are true when scoring (filtered ranking), never to generate candidates;
  * the entity-validity partition (`invalid`) must be computed on G_I by the caller (see constraints.violating_entities).
MRR counts 0 for a query whose answer is not among the candidates, so coverage is already inside MRR: do not multiply them.
"""
from __future__ import annotations

from dataclasses import dataclass

import numpy as np
import pandas as pd

from .kg import Graph, Query
from .rules import Rule, derive, derive_anchored, index_by_head


@dataclass
class Policy:
    name: str
    select: np.ndarray                      # bool per rule
    score: object                           # np.ndarray per rule, or a (score_if_entity_valid, score_if_entity_invalid) pair
    funvar_aware: bool = False              # conditional scores only: use the validity of the rule's FUNCTIONAL entity (topic or candidate), not always the topic
    anchor_aware: bool = False              # conditional scores only: use the validity of the entity bound to the CoPCA ANCHOR variable ?a in each derivation


def standard_policies(rules: list[Rule], tau: float = 0.4, k: float = 5.0, lambdas=()) -> dict[str, Policy]:
    pca = np.array([r.pca for r in rules]); pv = np.array([r.pv for r in rules]); pi = np.array([r.pi for r in rules])
    sv, si = np.array([r.sv for r in rules]), np.array([r.si for r in rules])
    bv, bi = np.array([r.bv for r in rules]), np.array([r.bi for r in rules])
    allr = np.ones(len(rules), bool)
    shrunk = ((sv + k * pca) / (bv + k), (si + k * pca) / (bi + k))
    P = [Policy("P0 all rules, score PCA", allr, pca),
         Policy(f"P1 PCA >= {tau} (current)", pca >= tau, pca),
         Policy(f"P2 PCA_valid >= {tau} (CoPCA)", pv >= tau, pv),
         Policy(f"P3 PCA_valid >= {tau} & PCA_invalid <= {1 - tau:.1f}", (pv >= tau) & (pi <= 1 - tau), pv),
         Policy("P4 all rules, soft score PCA_valid", allr, pv),
         Policy("P5 all rules, PCA + PCA_valid - PCA_invalid", allr, pca + pv - pi),
         Policy("P7 all rules, PCA first, PCA_valid as tie-break", allr, pca + 1e-3 * pv),
         Policy("P8 all rules, entity-conditional (PCA_valid | PCA_invalid)", allr, (pv, pi)),
         Policy(f"P9 PCA >= {tau} pool, entity-conditional (PRIMARY)", pca >= tau, (pv, pi)),
         Policy(f"P10 all rules, shrunk conditional (k={k:g})", allr, shrunk),
         Policy(f"P11 PCA >= {tau} pool, shrunk conditional (k={k:g})", pca >= tau, shrunk),
         Policy("P8a all rules, anchor-conditional (CoPCA definition)", allr, (pv, pi), anchor_aware=True),
         Policy(f"P9a PCA >= {tau} pool, anchor-conditional (CoPCA definition)", pca >= tau, (pv, pi), anchor_aware=True),
         Policy("P8f all rules, functional-entity conditional", allr, (pv, pi), True),
         Policy(f"P9f PCA >= {tau} pool, functional-entity conditional", pca >= tau, (pv, pi), True)]
    P += [Policy(f"PL lambda={lam:+g}: PCA + lambda*(PCA_valid - PCA_invalid)", allr, pca + lam * (pv - pi)) for lam in lambdas]
    return {p.name: p for p in P}


class Deriver:
    """Memoised derivation on a fixed graph: {rule: objects} for each (entity, relation)."""

    def __init__(self, g: Graph, rules: list[Rule], max_bindings: int = 2_000_000):
        self.g, self.rules, self.by_head, self.max_bindings, self._c = g, rules, index_by_head(rules), max_bindings, {}
        self.fun_sides = [r.fun_side for r in rules]

    def anchored(self, entity: str, relation: str):
        k = ("anchored", entity, relation)
        if k not in self._c:
            self._c[k] = derive_anchored(self.g, self.rules, self.by_head, entity, relation, self.max_bindings)
        return self._c[k]

    def __call__(self, entity: str, relation: str):
        k = (entity, relation)
        if k not in self._c:
            self._c[k] = derive(self.g, self.rules, self.by_head, entity, relation, self.max_bindings)
        return self._c[k]


def candidate_scores(derived: dict, policy: Policy, entity_invalid: bool, exclude=frozenset(), *, invalid=frozenset(), fun_sides=None, anchored=None) -> dict[str, float]:
    """Score of each candidate object = max over the selected rules that derive it (AMIE-style aggregation).

    Conditional policies pick the PCA_valid or the PCA_invalid of the rule according to the validity of one entity.  By default that entity is the topic of the
    query (`entity_invalid`).  With `policy.funvar_aware` and `fun_sides` (the side of the head on which each rule's functional variable sits) it is the topic for
    rules whose functional variable is the head subject and the CANDIDATE for those whose functional variable is the head object (`invalid` = entities that
    violate a shape)."""
    sc = policy.score
    out: dict[str, float] = {}
    if policy.anchor_aware and anchored is not None and isinstance(sc, tuple):
        for i, per in anchored.items():
            if not policy.select[i]:
                continue
            for y, anchors in per.items():
                if y in exclude:
                    continue
                v = max(sc[1][i] if a in invalid else sc[0][i] for a in anchors)
                if v > out.get(y, -1e18):
                    out[y] = float(v)
        return out
    for i, ys in derived.items():
        if not policy.select[i]:
            continue
        for y in ys:
            if y in exclude:
                continue
            if isinstance(sc, tuple):
                inv = (y in invalid) if (policy.funvar_aware and fun_sides is not None and fun_sides[i] == "object") else entity_invalid
                v = sc[1][i] if inv else sc[0][i]
            else:
                v = sc[i]
            if v > out.get(y, -1e18):
                out[y] = float(v)
    return out


def rank_of(scores: dict, hard: str):
    """Rank of `hard` (ties share the average rank), or None if it is not a candidate."""
    if hard not in scores:
        return None
    s = scores[hard]
    better = sum(1 for v in scores.values() if v > s)
    ties = sum(1 for y, v in scores.items() if v == s and y != hard)
    return 1 + better + ties / 2.0


def evaluate(queries: list[Query], deriver: Deriver, policies: dict[str, Policy], invalid=frozenset(), reference: str | None = None,
             boot: int = 10000, seed: int = 42, return_ranks: bool = False):
    """Filtered ranking of the hard answer for every policy. `invalid` = entities that violate a shape (computed on G_I)."""
    rng = np.random.default_rng(seed)
    n = len(queries)
    res = {}
    for name, p in policies.items():
        rows = []
        for q in queries:
            known = set(q.gold) - {q.hard}                                    # other true answers: not counted as errors (evaluation only)
            sc = candidate_scores(deriver(q.topic, q.relation), p, q.topic in invalid, known, invalid=invalid, fun_sides=deriver.fun_sides,
                                  anchored=deriver.anchored(q.topic, q.relation) if p.anchor_aware else None)
            rows.append((rank_of(sc, q.hard), len(sc)))
        res[name] = rows
    rr = {k: np.array([0.0 if r is None else 1.0 / r for r, _ in v]) for k, v in res.items()}
    ref = reference or next(iter(policies))
    ref_ranks = [r for r, _ in res[ref]]
    out = []
    for name, v in res.items():
        ranks = [r for r, _ in v]
        m = rr[name][rng.integers(0, n, size=(boot, n))].mean(1)
        d = rr[name] - rr[ref]
        dm = d[rng.integers(0, n, size=(boot, n))].mean(1)
        out.append({"policy": name, "n": n, "coverage": np.mean([r is not None for r in ranks]),
                    "Hits@1": np.mean([r is not None and r <= 1 for r in ranks]), "Hits@3": np.mean([r is not None and r <= 3 for r in ranks]),
                    "Hits@10": np.mean([r is not None and r <= 10 for r in ranks]), "MRR": rr[name].mean(),
                    "MRR_ci_lo": np.percentile(m, 2.5), "MRR_ci_hi": np.percentile(m, 97.5),
                    "dMRR_vs_ref": d.mean(), "dMRR_ci_lo": np.percentile(dm, 2.5), "dMRR_ci_hi": np.percentile(dm, 97.5),
                    "candidates_per_query": np.mean([c for _, c in v]), "queries_without_candidate": sum(c == 0 for _, c in v),
                    # a ranking can only change when a query has at least two candidates: these counters tell a null effect from an effect that cannot exist
                    "queries_multi_candidate": sum(c >= 2 for _, c in v), "queries_rank_changed_vs_ref": sum(x != y for x, y in zip(ranks, ref_ranks)),
                    "queries_top1_changed_vs_ref": sum((x == 1) != (y == 1) for x, y in zip(ranks, ref_ranks))})
    df = pd.DataFrame(out)
    return (df, {n: [r for r, _ in v] for n, v in res.items()}) if return_ranks else df


def alternative_evidence_coverage(queries, deriver: Deriver, policy: Policy, invalid=frozenset(), exclude_known=None) -> dict:
    """AEC: share of queries with at least one candidate (and with a candidate of the target relation: always, by construction of the query).
    `exclude_known(q)` should give the objects already visible in G_I (declared evidence)."""
    has = []
    for q in queries:
        ex = exclude_known(q) if exclude_known else set()
        has.append(len(candidate_scores(deriver(q.topic, q.relation), policy, q.topic in invalid, ex, invalid=invalid, fun_sides=deriver.fun_sides)) > 0)
    return {"AEC": float(np.mean(has)), "queries": len(has)}
