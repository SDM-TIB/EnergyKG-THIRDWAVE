"""Retrieval operators, context building and a persistent evidence store.

The evidence store is the fix for a defect observed on a real campaign: LLM-based retrievers returned other facts after a process restart (prompt
order depended on PYTHONHASHSEED), so E1 and E2 of the same question did not show the same declared facts for 79 of 100 ToG questions.  Here every
piece of evidence (declared facts, candidates, constraint statuses) is computed ONCE per (retriever, question, policy), persisted with fsync, and
reused by every condition, in this process or after any restart.
"""
from __future__ import annotations

import hashlib
import json
import os
import random
from dataclasses import dataclass
from pathlib import Path

import numpy as np

from .kg import Graph, IdMask, Query

MAX_DECLARED = 8
CONTEXT_BUDGET = 12


# ---------------------------------------------------------------------------- retrieval operators
def onehop(g: Graph, topic: str, k: int = MAX_DECLARED) -> list[tuple]:
    """Facts touching the topic entity (out- and in-going), canonical order (relation, subject, object), first k."""
    facts = {(topic, r, o) for r, o in g.out.get(topic, ())} | {(s, r, topic) for s, r in g.inn.get(topic, ())}
    return sorted(facts, key=lambda f: (f[1], f[0], f[2]))[:k]


class TfidfRetriever:
    """'Vanilla' retrieval: facts are verbalised as short texts and ranked by TF-IDF cosine against the question.
    DIGIMON's vanilla RAG embeds text chunks; this lexical variant needs no embedding model and is deterministic."""

    def __init__(self, g: Graph, mask: IdMask | None = None, k: int = MAX_DECLARED):
        from sklearn.feature_extraction.text import TfidfVectorizer
        self.mask, self.k = mask or IdMask(enabled=False), k
        self.facts = sorted(g.facts)
        docs = [" ".join(self.mask.fact(f)) for f in self.facts]
        self.vec = TfidfVectorizer(token_pattern=r"[A-Za-z0-9_]+", lowercase=True)
        self.X = self.vec.fit_transform(docs)

    def __call__(self, question_text: str) -> list[tuple]:
        q = self.vec.transform([question_text])
        sims = (self.X @ q.T).toarray().ravel()
        order = np.lexsort((np.arange(len(sims)), -sims))[: self.k]        # ties broken by index: deterministic
        return [self.facts[i] for i in order if sims[i] > 0]


# ---------------------------------------------------------------------------- context
STATUS = {"valid": "COMPLIANT", "invalid": "CONFLICTING"}


def status_label(status: str) -> str:
    return STATUS.get(status, "UNKNOWN")


def build_context(declared, candidates, budget: int = CONTEXT_BUDGET, style: str | None = "plain", statuses: dict | None = None,
                  max_declared: int = MAX_DECLARED) -> list[tuple]:
    """[(fact, label)]: declared facts first (at most `max_declared`), then the best candidates until `budget`.

    style: None  -> no candidates (retrieval only)
           'plain'    INFERRED(conf=x)
           'status'   INFERRED(conf=x) | CONSTRAINT_STATUS=...         (annotation, ranking unchanged)
           'explicit' ... | OWA=NOT_FALSE
           'gate'     INFERRED(conf=x), CONFLICTING candidates are dropped (hard gate)
    `statuses` maps a candidate fact to 'valid' / 'invalid' / 'unresolved' (the placebo is a permutation of the statuses made by the caller)."""
    ctx = [(tuple(f), "DECLARED") for f in declared[:max_declared]]
    if style is None:
        return ctx
    room = budget - len(ctx)
    for c in sorted(candidates, key=lambda c: (-c["score"], tuple(c["fact"]))):
        if room <= 0:
            break
        f = tuple(c["fact"])
        st = (statuses or {}).get(f, "unresolved")
        if style == "gate" and st == "invalid":
            continue
        label = f"INFERRED(conf={c['score']:.2f})"
        if style in ("status", "explicit"):
            label += f" | CONSTRAINT_STATUS={status_label(st)}"
            if style == "explicit":
                label += " | OWA=NOT_FALSE"
        ctx.append((f, label)); room -= 1
    return ctx


def context_hash(ctx) -> str:
    return hashlib.sha256(json.dumps([[list(f), l] for f, l in ctx], ensure_ascii=False).encode()).hexdigest()[:16]


def permute_statuses(all_statuses: list[str], seed: int = 42) -> list[str]:
    """Placebo: the same multiset of statuses, assigned to other candidates (global permutation, fixed seed)."""
    s = list(all_statuses); random.Random(seed).shuffle(s)
    return s


# ---------------------------------------------------------------------------- persistent evidence store
class EvidenceStore:
    """Append-only JSONL, one record per key, flush + fsync on every write. Reading is tolerant to a truncated last line."""

    def __init__(self, path: str):
        self.path = Path(path); self.path.parent.mkdir(parents=True, exist_ok=True)
        self._d: dict = {}
        if self.path.exists():
            for line in open(self.path, encoding="utf-8"):
                try:
                    r = json.loads(line); self._d[r["key"]] = r["value"]
                except Exception:
                    continue
        if self.path.exists() and self.path.stat().st_size and not open(self.path, "rb").read()[-1:] == b"\n":
            with open(self.path, "ab") as f:                       # a killed process may leave a fragment: isolate it on its own line
                f.write(b"\n")

    def __contains__(self, key):
        return key in self._d

    def get(self, key):
        return self._d.get(key)

    def put(self, key: str, value):
        self._d[key] = value
        with open(self.path, "a", encoding="utf-8") as f:
            f.write(json.dumps({"key": key, "value": value}, ensure_ascii=False) + "\n"); f.flush(); os.fsync(f.fileno())

    def get_or_build(self, key: str, build):
        if key not in self._d:
            self.put(key, build())
        return self._d[key]
