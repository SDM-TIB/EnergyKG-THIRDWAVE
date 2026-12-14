"""Conditions as operator chains and a resumable RAG runner.

A condition is a configuration of DIGIMON-style operators:   retrieval  ->  [inference]  ->  [constraint operator]  ->  generation.
  Z0  zero-shot (no context)                          V1  vanilla (TF-IDF over verbalised facts)         G1  one-hop retrieval  (== v20 E1)
  N1  G1 + rule candidates, policy P1 (PCA >= tau)    N2  G1 + rule candidates, primary policy P9 (entity-conditional CoPCA score)
  N2s annotation with the constraint status           N2p placebo (statuses permuted)                    N2x explicit OWA annotation
  N2g hard gate (CONFLICTING candidates dropped)
Records are written in the v20 checkpoint schema (plus `context_hash`) so the existing analysis tools (v20_metrics_tables, v20_run_check, ...) work on them.
"""
from __future__ import annotations

import json
import os
import time
from dataclasses import dataclass
from pathlib import Path

from .context import (CONTEXT_BUDGET, EvidenceStore, TfidfRetriever, build_context, context_hash, onehop, permute_statuses)
from .kg import Graph, IdMask, Query
from .llm import ChatClient
from .metrics import aggregate
from .symbolic import Deriver, Policy, candidate_scores

SYSTEM_PROMPT = (
    "You answer a knowledge-graph question using ONLY the supplied facts.\n"
    "DECLARED facts are explicit KG facts.\n"
    "INFERRED(conf=X) facts are derived by symbolic rules with confidence X in [0,1].\n"
    "A CONSTRAINT_STATUS label is an evidence annotation, not a truth claim: COMPLIANT means the candidate induced no new SHACL violation, "
    "CONFLICTING means it induced a new violation, and UNKNOWN means the constraint result is unavailable or unresolved.\n"
    "Under open-world semantics, absence is not negation and CONFLICTING/UNKNOWN do not mean FALSE.\n"
    "Return only a comma-separated list of entity names.\n"
    "Do not explain your reasoning.\n"
    "If the facts are insufficient, return UNKNOWN."
)


@dataclass(frozen=True)
class Condition:
    name: str
    retrieval: str | None            # None | 'tfidf' | 'onehop'
    inference: str | None = None     # 'P1' | 'P9' | any policy-name prefix, or None
    constraint: str | None = None    # None -> plain candidates ; 'status' | 'explicit' | 'gate' | 'placebo'


CONDITIONS = {c.name: c for c in [
    Condition("Z0", None), Condition("V1", "tfidf"), Condition("G1", "onehop"),
    Condition("N1", "onehop", "P1"), Condition("N2", "onehop", "P9"),
    Condition("N2s", "onehop", "P9", "status"), Condition("N2x", "onehop", "P9", "explicit"),
    Condition("N2g", "onehop", "P9", "gate"), Condition("N2p", "onehop", "P9", "placebo"),
]}


def format_context(ctx) -> str:
    return "\n".join(f"{label} | {f[0]} | {f[1]} | {f[2]}" for f, label in ctx)


def build_messages(question: str, ctx) -> list[dict]:
    return [{"role": "user", "content": f"{SYSTEM_PROMPT}\n\nQUESTION:\n{question}\n\nCONTEXT:\n{format_context(ctx)}"}]


class Runner:
    def __init__(self, g_inc: Graph, rules, policies: dict[str, Policy], llm: ChatClient, store: EvidenceStore, dataset: str, retriever: str = "onehop",
                 mask: IdMask | None = None, invalid=frozenset(), auditor=None, budget: int = CONTEXT_BUDGET):
        self.g, self.rules, self.policies, self.llm, self.store = g_inc, rules, policies, llm, store
        self.dataset, self.retriever, self.mask, self.invalid = dataset, retriever, mask or IdMask(enabled=False), invalid
        self.auditor, self.budget = auditor, budget
        self.deriver = Deriver(g_inc, rules)
        self._tfidf = None
        self._placebo = {}

    # ---------------------------------------------------------------- evidence (computed once, persisted)
    def policy(self, prefix: str) -> Policy:
        return next(p for n, p in self.policies.items() if n.startswith(prefix + " "))

    def declared(self, q: Query, kind: str):
        def build():
            if kind == "tfidf":
                self._tfidf = self._tfidf or TfidfRetriever(self.g, self.mask)
                return [list(f) for f in self._tfidf(self.mask.query_text(q))]
            return [list(f) for f in onehop(self.g, q.topic)]
        return [tuple(f) for f in self.store.get_or_build(f"decl|{kind}|{q.qid}", build)]

    def candidates(self, q: Query, pol: str):
        def build():
            sc = candidate_scores(self.deriver(q.topic, q.relation), self.policy(pol), q.topic in self.invalid, exclude=set(self.g.sp[(q.topic, q.relation)]),
                                  invalid=self.invalid, fun_sides=self.deriver.fun_sides)
            return [{"fact": [q.topic, q.relation, c], "score": s} for c, s in sorted(sc.items(), key=lambda kv: (-kv[1], kv[0]))]
        return self.store.get_or_build(f"cand|{pol}|{q.qid}", build)

    def statuses(self, q: Query, cands):
        def build():
            if self.auditor is None:
                return {"|".join(c["fact"]): "unresolved" for c in cands}
            return {"|".join(c["fact"]): self.auditor.status(tuple(c["fact"]))["status"] for c in cands}
        return self.store.get_or_build(f"stat|{q.qid}|" + "#".join("|".join(c["fact"]) for c in cands), build)

    # ---------------------------------------------------------------- one question under one condition
    def context_for(self, cond: Condition, q: Query, placebo_map=None):
        if cond.retrieval is None:
            return [], [], {}
        declared = self.declared(q, cond.retrieval)
        if cond.inference is None:
            return build_context(declared, [], style=None), [], {}
        cands = self.candidates(q, cond.inference)
        st = {tuple(k.split("|")): v for k, v in self.statuses(q, cands).items()} if cond.constraint else {}
        style = "plain" if cond.constraint is None else "status" if cond.constraint == "placebo" else cond.constraint
        if cond.constraint == "placebo" and placebo_map is not None:
            st = {f: placebo_map.get(f, v) for f, v in st.items()}
        return build_context(declared, cands, self.budget, style, st), cands, st

    def placebo_map(self, queries, cond: Condition):
        """One global permutation of the statuses of all candidates of the question set (same facts and order, other statuses)."""
        facts, vals = [], []
        for q in queries:
            for k, v in self.statuses(q, self.candidates(q, cond.inference)).items():
                facts.append(tuple(k.split("|"))); vals.append(v)
        return dict(zip(facts, permute_statuses(vals)))

    # ---------------------------------------------------------------- resumable run
    def run(self, cond_name: str, queries: list[Query], out_path: str, progress=None) -> list[dict]:
        cond = CONDITIONS[cond_name]
        path = Path(out_path); path.parent.mkdir(parents=True, exist_ok=True)
        done = {}
        if path.exists():
            for line in open(path, encoding="utf-8"):
                try:
                    r = json.loads(line); done[r["question_id"]] = r
                except Exception:
                    continue                                          # a truncated last line must not destroy resume
            if path.stat().st_size and open(path, "rb").read()[-1:] != b"\n":
                open(path, "ab").write(b"\n")
        placebo = self.placebo_map(queries, cond) if cond.constraint == "placebo" else None
        for q in queries:
            if q.qid in done:
                continue
            ctx, cands, st = self.context_for(cond, q, placebo)
            shown = {tuple(f) for f, l in ctx}
            text = self.mask.query_text(q)
            try:
                raw, status = self.llm.chat(build_messages(text, [(self.mask.fact(f), l) for f, l in ctx]), purpose="answer", track_key=f"{cond_name}|{q.qid}"), "OK"
            except Exception as e:                                    # recorded, never silently dropped
                raw, status = f"ERROR: {e}", "ERROR"
            rec = {"protocol_version": "v22", "dataset": self.dataset, "retriever": self.retriever, "model_id": self.llm.model_id, "condition": cond_name,
                   "question_id": q.qid, "question": text, "topic_entity": self.mask.entity(q.topic), "relation": q.relation,
                   "hard_answer": self.mask.entity(q.hard), "hard_answer_clear": q.hard, "gold_answers": sorted(self.mask.entity(g) for g in q.gold),
                   "prediction_raw": raw, "llm_status": status,
                   "context_facts": [[list(self.mask.fact(f)), l] for f, l in ctx], "context_hash": context_hash([(self.mask.fact(f), l) for f, l in ctx]),
                   "declared_count": sum(1 for _, l in ctx if l == "DECLARED"), "inferred_count": sum(1 for _, l in ctx if l != "DECLARED"),
                   "evidence_inferred": [list(self.mask.fact(tuple(c["fact"]))) for c in cands], "n_returned": len(cands),
                   "n_shown": sum(1 for c in cands if tuple(c["fact"]) in shown),
                   "shacl_status": [{"fact": list(f), "status": v} for f, v in st.items()], "completed_at": time.time()}
            with open(path, "a", encoding="utf-8") as f:
                f.write(json.dumps(rec, ensure_ascii=False) + "\n"); f.flush(); os.fsync(f.fileno())
            done[q.qid] = rec
            if progress:
                progress(len(done))
        return [done[q.qid] for q in queries if q.qid in done]


def summarize(records: list[dict]) -> dict:
    return aggregate((r["prediction_raw"], r["gold_answers"], r["hard_answer"]) for r in records)


def matched_declared(a: list[dict], b: list[dict]) -> dict:
    """Share of questions where two conditions show exactly the same DECLARED facts (same facts, same order): the validity condition of any
    contrast between them (E2 - E1 is only a statement about inference if both see the same retrieval)."""
    da = {r["question_id"]: [(tuple(f), l) for f, l in r["context_facts"] if l == "DECLARED"] for r in a}
    db = {r["question_id"]: [(tuple(f), l) for f, l in r["context_facts"] if l == "DECLARED"] for r in b}
    common = sorted(set(da) & set(db))
    same = sum(da[q] == db[q] for q in common)
    return {"questions": len(common), "identical": same, "share": same / len(common) if common else float("nan")}
