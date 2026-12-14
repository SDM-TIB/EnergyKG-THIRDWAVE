#!/usr/bin/env python3
"""G6 (partial, NO LLM): invariants of the annotation arms N1 / N1-SA / N1-SP on the audited candidate traces.  Declares NO gate PASS.
Builds, with nsrag.context.build_context, the candidate block of each arm for every question and checks (protocol v1.3 section 12.4):
  1. N1-SA has exactly the same candidates in the same order as N1 (nothing removed);  2. N1-SP has the same candidates in the same order;
  3. the statuses of N1-SP are a permutation of those of N1-SA (same multiset over the KG);  4. label formats identical for SA and SP.
Also counts qids whose SA block differs from N1 (annotation visible), from SP (status assignment differs) and the SEMANTIC stratum (>=1 CONFLICTING candidate).
NOT covered: declared facts, full prompt text, v24 reproduction hashes (they need the v24 prompt builder and its stored prompts) -> those G6 fields stay null.
Usage: python3 -I audit_g6_status_arms.py NSRAG_PKG_DIR AUDIT_OUT_DIR(G3G5_OUT_x) OUT.json [--merge-manifests]
"""
import sys, os, json, collections
pkg, root, out = sys.argv[1:4]; sys.path.insert(0, pkg)
from nsrag.context import build_context, permute_statuses
res = {}
for kg in sorted(d for d in os.listdir(root) if os.path.exists(os.path.join(root, d, "candidate_traces.json"))):
    T = json.load(open(os.path.join(root, kg, "candidate_traces.json"), encoding="utf-8"))
    allc = [(t["qid"], tuple(c["fact"]), c) for t in T for c in t["candidates"]]
    sa_status = {(q, f): c["shacl_status"] for q, f, c in allc}
    perm = permute_statuses([c["shacl_status"] for _, _, c in allc], 42); sp_status = {(q, f): s for (q, f, _), s in zip(allc, perm)}
    mism = collections.Counter(); n_sa_vis = n_sa_ne_sp = n_sem = n_q_cands = 0; label_fmt_bad = 0
    for t in T:
        q = t["qid"]; cands = [{"fact": c["fact"], "score": c["pca"]} for c in t["candidates"]]
        n1 = build_context([], cands, style="plain"); sa = build_context([], cands, style="status", statuses={tuple(c["fact"]): sa_status[(q, tuple(c["fact"]))] for c in t["candidates"]})
        sp = build_context([], cands, style="status", statuses={tuple(c["fact"]): sp_status[(q, tuple(c["fact"]))] for c in t["candidates"]})
        facts = lambda ctx: [f for f, _ in ctx]
        if facts(sa) != facts(n1): mism["sa_candidates_differ_from_n1"] += 1
        if facts(sp) != facts(n1): mism["sp_candidates_differ_from_n1"] += 1
        if len(sa) != len(n1) or len(sp) != len(n1): mism["a_candidate_was_removed"] += 1
        if n1: n_q_cands += 1
        n_sa_vis += sa != n1; n_sa_ne_sp += sa != sp; n_sem += any(c["shacl_status"] == "invalid" for c in t["candidates"])
        base = lambda ctx: [l.split(" | CONSTRAINT_STATUS=")[0] for _, l in ctx]
        if base(sa) != base(sp): label_fmt_bad += 1
    multiset_ok = collections.Counter(sa_status.values()) == collections.Counter(sp_status.values())
    res[kg] = {"n_questions": len(T), "n_questions_with_candidates": n_q_cands, "n_candidates": len(allc), "status_multiset_SA": dict(collections.Counter(sa_status.values())), "status_multiset_SP": dict(collections.Counter(sp_status.values())),
               "status_placebo_multiset_mismatch_count": 0 if multiset_ok else 1, "arm_structure_mismatches": dict(mism), "label_format_mismatch_count": label_fmt_bad,
               "qids_SA_prompt_differs_from_N1": n_sa_vis, "qids_SA_prompt_differs_from_SP": n_sa_ne_sp, "qids_semantic_stratum_conflicting_candidate": n_sem,
               "scope": "candidate blocks only (declared facts, full prompts and v24 hashes not covered)", "permutation_seed": 42, "permutation_order": "(qid, candidate) in trace order; v24's own permutation order is NOT reproduced here"}
json.dump(res, open(out, "w"), indent=1, ensure_ascii=False)
for kg, r in res.items(): print(kg, {k: r[k] for k in ("status_placebo_multiset_mismatch_count", "arm_structure_mismatches", "label_format_mismatch_count", "qids_SA_prompt_differs_from_N1", "qids_SA_prompt_differs_from_SP", "qids_semantic_stratum_conflicting_candidate")})
if "--merge-manifests" in sys.argv:
    for kg, r in res.items():
        mp = os.path.join(root, kg, "manifest.json"); m = json.load(open(mp, encoding="utf-8"))
        ok = not r["arm_structure_mismatches"] and r["label_format_mismatch_count"] == 0
        m["paired_prompt_audit"]["status_placebo_multiset_mismatch_count"] = r["status_placebo_multiset_mismatch_count"]
        m["paired_prompt_audit_note"] = "only status_placebo_multiset_mismatch_count is computed (audit_g6_status_arms.py); the other G6 fields stay null until the v24 prompt builder is audited"
        json.dump(m, open(mp, "w"), indent=1, ensure_ascii=False)
