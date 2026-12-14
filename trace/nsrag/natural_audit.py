"""Natural audit (NO LLM).  What would the differential SHACL check do to the evidence the v24 campaign really shows?

It re-runs the v24 context builder (same questions, same removed facts, same rules, same groundings, same `ns_retrieve_like` parameters, same 4-candidate cap) through a read-only hook,
and for every candidate line that the model would have seen (`records[qid]["inferred"]`) asks the constraint engine whether adding it creates a NEW violation.  Nothing is written to the v24 results.
Reported per set: questions with at least one candidate; candidates flagged; questions whose candidate list the filter would change; CORRECT candidates (the fact (topic, relation, gold object))
that would be removed; flagged share among correct and incorrect candidates; questions whose subject ALREADY violates the shape (a new violation is structurally impossible there); latency.
`answer_in_ctx` is NOT used: it only says that the answer ENTITY occurs in the context.
"""
from __future__ import annotations

import json
import time
from collections import Counter
from pathlib import Path

import pandas as pd

from .ec import SHAPE, restrict_shapes
from .v24 import build_kg


def natural_audit(name, kg_nt, e8_csv, artifacts, shapes_ttl, only=("EXT",), n_ext=1000, seed=42, shape=SHAPE, log=print, n_rnd=1000, cap_rnd=300):
    """shape: a shape name, a list of names, or None = ALL shapes of the (unmodified, official) shape file."""
    import rdflib
    from .constraints import ShapeAuditor
    t0 = time.time()
    data = rdflib.Graph(); data.parse(str(kg_nt), format="nt"); shapes = rdflib.Graph(); shapes.parse(str(shapes_ttl), format="turtle")
    rows_out, lat, summary, covered = [], [], {}, set(); lat_rel = []; shape_names = set()

    def hook(origin, b, rows, removed, recs):
        au = ShapeAuditor(data, shapes, removed=removed)
        if shape:
            restrict_shapes(au, [shape] if isinstance(shape, str) else list(shape))
        shape_names.update(au.queries)
        covered.update(p for pats in au.patterns.values() for _, p, _ in pats)                  # relations that appear in a shape pattern (what the shapes can see)
        viol = au.violating_entities()
        for q in rows:
            qid = q["question_id"]; r = recs[qid]; topic, rel, hard = q["topic_entity"], q["relation"], q["hard_answer"]
            gold = set(q.get("gold_answers") or [hard]) | {hard}
            t1 = time.perf_counter(); hard_fl = au.delta_new((topic, rel, hard))["status"] == "invalid"; lat.append((time.perf_counter() - t1) * 1000)
            cands = [f for f, _ in r["inferred"]]
            for rank, f in enumerate(cands):
                t1 = time.perf_counter(); res = au.delta_new(f); st = res["status"]; ms = (time.perf_counter() - t1) * 1000; lat.append(ms); lat_rel.append((f[1] in covered, ms))
                rows_out.append({"set": origin, "batch": b, "qid": qid, "rank": rank, "n_candidates": len(cands), "relation": rel, "cand_relation": f[1], "on_target_relation": f[1] == rel,
                                 "self_loop": f[0] == f[2], "correct": bool(f[0] == topic and f[1] == rel and f[2] in gold), "status": st, "flagged": st == "invalid", "cand_subject": f[0], "cand_object": f[2], "in_complete_graph": (lambda t: t is not None and t in data)(au._triple(f)), "in_incomplete_graph": (lambda t: t is not None and t in au.rdf)(au._triple(f)),
                                 "covered_relation": f[1] in covered, "answer_entity_in_candidate": hard in (f[0], f[2]), "shapes_flagged": "|".join(sorted({sh for sh, _ in res["new"]})),
                                 "subject_already_violating": topic in viol, "hard_would_be_flagged": bool(hard_fl)})
            if not cands:
                rows_out.append({"set": origin, "batch": b, "qid": qid, "rank": -1, "n_candidates": 0, "relation": rel, "cand_relation": None, "on_target_relation": False, "self_loop": False,
                                 "correct": False, "status": "none", "flagged": False, "cand_subject": None, "cand_object": None, "in_complete_graph": False, "in_incomplete_graph": False, "covered_relation": False, "answer_entity_in_candidate": False, "shapes_flagged": "", "subject_already_violating": topic in viol, "hard_would_be_flagged": bool(hard_fl)})
        log(f"[{name}] audited {origin} batch {b}: {len(rows)} questions ({time.time() - t0:.0f} s)")

    build_kg(name, kg_nt, e8_csv, artifacts, n_ext=n_ext, seed=seed, log=log, only=set(only), on_batch=hook, n_rnd=n_rnd, cap_rnd=cap_rnd)
    df = pd.DataFrame(rows_out)
    for o in only:
        d = df[df["set"] == o]; c = d[d["rank"] >= 0]; q = d.drop_duplicates("qid")
        qc = c.groupby("qid").agg(n=("qid", "size"), fl=("flagged", "sum"))
        cf = c[c.correct & c.flagged].qid.nunique()
        summary[o] = {
            "questions": int(q.qid.nunique()), "questions_with_a_candidate": int(c.qid.nunique()), "candidates_shown": int(len(c)),
            "candidates_on_target_relation": int(c.on_target_relation.sum()), "candidates_self_loop": int(c.self_loop.sum()),
            "candidates_flagged": int(c.flagged.sum()), "share_flagged": round(float(c.flagged.mean()), 4) if len(c) else None,
            "candidates_unresolved": int((c.status == "unresolved").sum()),
            "questions_whose_list_would_change": int(c[c.flagged].qid.nunique()),
            "questions_with_a_correct_candidate": int(c[c.correct].qid.nunique()), "correct_candidates": int(c.correct.sum()), "correct_candidates_flagged": int((c.correct & c.flagged).sum()),
            "questions_losing_their_correct_candidate": int(cf),
            "share_flagged_among_incorrect_candidates": round(float(c[~c.correct].flagged.mean()), 4) if (~c.correct).any() else None,
            "share_flagged_among_correct_candidates": round(float(c[c.correct].flagged.mean()), 4) if c.correct.any() else None,
            "questions_subject_already_violating": int(q.subject_already_violating.sum()), "questions_hard_answer_would_be_flagged": int(q.hard_would_be_flagged.sum()),
            "questions_where_all_candidates_flagged": int((qc.fl == qc.n).sum()),
            "candidates_on_relations_seen_by_a_shape": int(c.covered_relation.sum()), "flagged_among_covered": int((c.covered_relation & c.flagged).sum()),
            "share_flagged_among_covered": round(float(c[c.covered_relation].flagged.mean()), 4) if c.covered_relation.any() else None,
            "questions_with_a_covered_candidate": int(c[c.covered_relation].qid.nunique()),
            "questions_whose_candidates_would_ALL_be_removed": int((qc.fl == qc.n).sum()),
            "candidates_containing_the_answer_entity": int(c.answer_entity_in_candidate.sum()), "questions_with_such_a_candidate": int(c[c.answer_entity_in_candidate].qid.nunique()),
            "answer_entity_candidates_flagged": int((c.answer_entity_in_candidate & c.flagged).sum()), "questions_losing_an_answer_entity_candidate": int(c[c.answer_entity_in_candidate & c.flagged].qid.nunique()),
            "questions_with_a_target_relation_candidate": int(c[c.on_target_relation].qid.nunique()),
            "candidates_true_in_complete_graph": int(c.in_complete_graph.sum()), "flagged_true_in_complete_graph": int((c.flagged & c.in_complete_graph).sum()),
            "covered_unflagged_true_in_complete_graph": int((c.covered_relation & ~c.flagged & c.in_complete_graph).sum()), "covered_unflagged": int((c.covered_relation & ~c.flagged).sum()),
            "share_true_among_flagged": round(float(c[c.flagged].in_complete_graph.mean()), 4) if c.flagged.any() else None,
            "share_true_among_covered_unflagged": round(float(c[c.covered_relation & ~c.flagged].in_complete_graph.mean()), 4) if (c.covered_relation & ~c.flagged).any() else None,
            "share_true_among_all_candidates": round(float(c.in_complete_graph.mean()), 4) if len(c) else None,
            "flagged_by_shape": dict(Counter(x for v in c[c.flagged].shapes_flagged for x in v.split("|"))),
            "flagged_by_candidate_relation": c[c.flagged].cand_relation.value_counts().to_dict(),
            "candidates_by_relation_top10": c.cand_relation.value_counts().head(10).to_dict()}
    cov = sorted(ms for ok, ms in lat_rel if ok); unc = sorted(ms for ok, ms in lat_rel if not ok)
    summary["latency_ms_covered_relation"] = {"n": len(cov), "median": round(cov[len(cov) // 2], 3) if cov else None, "p95": round(cov[int(len(cov) * 0.95)], 3) if cov else None}
    summary["latency_ms_uncovered_relation"] = {"n": len(unc), "median": round(unc[len(unc) // 2], 3) if unc else None, "p95": round(unc[int(len(unc) * 0.95)], 3) if unc else None}
    summary["shapes_in_audit"] = sorted(shape_names); summary["relations_seen_by_shapes"] = sorted(covered)
    summary["delta_calls"] = len(lat); summary["delta_ms_median"] = round(sorted(lat)[len(lat) // 2], 3) if lat else None; summary["delta_ms_p95"] = round(sorted(lat)[int(len(lat) * 0.95)], 3) if lat else None
    summary["seconds"] = round(time.time() - t0, 1); summary["shape"] = shape if shape else "ALL shapes of the file"; summary["n_questions_note"] = "correct_candidates is 0 by construction: the builder excludes the hidden head (exclude_heads=removed); use candidates_containing_the_answer_entity"; summary["only"] = list(only)
    return summary, df


def write_audit(summary, df, out_dir, name):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    df.to_csv(out / f"NATURAL_AUDIT_candidates_{name}.csv", index=False)
    (out / f"NATURAL_AUDIT_{name}.json").write_text(json.dumps(summary, indent=1, ensure_ascii=False))
