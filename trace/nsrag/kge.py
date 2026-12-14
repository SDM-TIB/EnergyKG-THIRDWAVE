"""A small TransE baseline and a rule+KGE hybrid.

This is a SPaRKLE-STYLE COMPARATOR: SPaRKLE (K-CAP 2023) combines symbolic rules (AMIE with the PCA heuristic) with knowledge-graph embeddings.
The original implementation was not available to the authors of this package; the hybrid here simply fuses the rule score with the TransE
plausibility of each rule candidate (min-max normalised, fixed weight).  Use it as a reference point, not as a reproduction of SPaRKLE.
Hyper-parameters are untuned defaults.
"""
from __future__ import annotations

import numpy as np

from .kg import Graph, Query
from .symbolic import Deriver, Policy, candidate_scores, rank_of


class TransE:
    def __init__(self, dim: int = 50, epochs: int = 150, lr: float = 0.02, margin: float = 1.0, batch: int = 512, seed: int = 42):
        self.dim, self.epochs, self.lr, self.margin, self.batch, self.seed = dim, epochs, lr, margin, batch, seed

    def fit(self, g: Graph) -> "TransE":
        rng = np.random.default_rng(self.seed)
        self.ents = sorted(g.entities()); self.rels = sorted({r for _, r, _ in g.facts})
        self.e2i = {e: i for i, e in enumerate(self.ents)}; r2i = {r: i for i, r in enumerate(self.rels)}
        T = np.array([(self.e2i[s], r2i[r], self.e2i[o]) for s, r, o in sorted(g.facts)])
        b = 6.0 / np.sqrt(self.dim)
        E = rng.uniform(-b, b, (len(self.ents), self.dim)); R = rng.uniform(-b, b, (len(self.rels), self.dim))
        R /= np.linalg.norm(R, axis=1, keepdims=True)
        for _ in range(self.epochs):
            E /= np.maximum(np.linalg.norm(E, axis=1, keepdims=True), 1e-9)
            for idx in np.array_split(rng.permutation(len(T)), max(1, len(T) // self.batch)):
                h, r, t = T[idx, 0], T[idx, 1], T[idx, 2]
                corrupt_head = rng.random(len(idx)) < 0.5
                nh = np.where(corrupt_head, rng.integers(0, len(self.ents), len(idx)), h)
                nt = np.where(corrupt_head, t, rng.integers(0, len(self.ents), len(idx)))
                dp = E[h] + R[r] - E[t]; dn = E[nh] + R[r] - E[nt]
                viol = (self.margin + np.abs(dp).sum(1) - np.abs(dn).sum(1)) > 0
                if not viol.any():
                    continue
                sp, sn = np.sign(dp[viol]), np.sign(dn[viol]); g_, g_n = self.lr, self.lr
                np.add.at(E, h[viol], -g_ * sp); np.add.at(E, t[viol], g_ * sp); np.add.at(R, r[viol], -g_ * sp)
                np.add.at(E, nh[viol], g_n * sn); np.add.at(E, nt[viol], -g_n * sn); np.add.at(R, r[viol], g_n * sn)
        E /= np.maximum(np.linalg.norm(E, axis=1, keepdims=True), 1e-9)
        self.E, self.R, self.r2i = E, R, r2i
        return self

    def tail_scores(self, head: str, relation: str) -> np.ndarray | None:
        """Plausibility (higher = better) of every entity as the tail of (head, relation, ?); None if head or relation is unknown."""
        if head not in self.e2i or relation not in self.r2i:
            return None
        return -np.abs(self.E[self.e2i[head]] + self.R[self.r2i[relation]] - self.E).sum(1)

    def score(self, head: str, relation: str, tail: str) -> float:
        s = self.tail_scores(head, relation)
        return float("-inf") if s is None or tail not in self.e2i else float(s[self.e2i[tail]])


def kge_only_ranks(queries: list[Query], model: TransE):
    """Filtered rank of the hard answer among ALL entities (the standard KG-completion protocol)."""
    out = []
    for q in queries:
        s = model.tail_scores(q.topic, q.relation)
        if s is None or q.hard not in model.e2i:
            out.append(None); continue
        s = s.copy()
        for e in set(q.gold) - {q.hard}:
            if e in model.e2i:
                s[model.e2i[e]] = -np.inf
        v = s[model.e2i[q.hard]]
        out.append(1 + int((s > v).sum()) + 0.5 * (int((s == v).sum()) - 1))
    return out


def minmax(d: dict) -> dict:
    if not d:
        return {}
    lo, hi = min(d.values()), max(d.values())
    return {k: (0.5 if hi == lo else (v - lo) / (hi - lo)) for k, v in d.items()}


def hybrid_ranks(queries, deriver: Deriver, policy: Policy, model: TransE, invalid=frozenset(), alpha: float = 0.5):
    """Rank rule candidates by alpha * rule score + (1 - alpha) * TransE score (both min-max normalised over the candidate set)."""
    out = []
    for q in queries:
        known = set(q.gold) - {q.hard}
        rs = candidate_scores(deriver(q.topic, q.relation), policy, q.topic in invalid, known, invalid=invalid, fun_sides=deriver.fun_sides)
        ks = {c: model.score(q.topic, q.relation, c) for c in rs}
        ks = {c: v for c, v in ks.items() if np.isfinite(v)} or {c: 0.0 for c in rs}
        rn, kn = minmax(rs), minmax(ks)
        hy = {c: alpha * rn[c] + (1 - alpha) * kn.get(c, 0.0) for c in rs}
        out.append(rank_of(hy, q.hard))
    return out


def summarize(name: str, ranks) -> dict:
    n = len(ranks)
    rr = np.array([0.0 if r is None else 1.0 / r for r in ranks])
    return {"method": name, "n": n, "coverage": np.mean([r is not None for r in ranks]), "Hits@1": np.mean([r is not None and r <= 1 for r in ranks]),
            "Hits@3": np.mean([r is not None and r <= 3 for r in ranks]), "Hits@10": np.mean([r is not None and r <= 10 for r in ranks]), "MRR": rr.mean()}
