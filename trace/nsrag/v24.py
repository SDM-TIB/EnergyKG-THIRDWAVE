"""Builder of the v24 campaign: question sets, contexts, masking, controls, FINAL prompts and their audits.  Pure CPU, deterministic, no LLM call.

QUESTION SETS (per KG)
  ORIG : the first 100 questions of the campaign v20 (BRINK-style, as implemented by the campaign code), removed heads = ALL test heads, exactly as v20.
  EXT  : "BRINK-like" extension (same pool, same order, same seed, facts the campaign did not use), value relations excluded, batches of 100 heads removed together.   NOT an official BRINK benchmark.
  RND  : random held-out facts (value relations excluded), batches of 100 heads removed together; evidence from a table of groundings with a LARGER cap (the v20 table is coupled to the BRINK questions).
CONTEXT (as v20): up to 8 DECLARED facts (one-hop neighbourhood sorted by relation, subject, object), then INFERRED(conf=X) candidates up to 12 lines in total.
CONDITIONS: G1 (declared only), N1 (declared + symbolic candidates), PL (candidates replaced by facts of OTHER entities), PS (candidates keep subject, relation, confidence; object substituted); each with MASKED identifiers,
            plus G1 and N1 with VISIBLE names.   Identical prompts are answered once (a question without candidates has G1 = N1 = PL = PS).
"""
from __future__ import annotations

import hashlib
import json
import random
from collections import defaultdict
from pathlib import Path

from .benchmark import eligible_pool, extension, fact_id, make_question_template, split_pool
from .controls import (EntityMasker, _ngram_hits, build_truth_index, make_placebo, make_swapped_placebo, render_prompt, value_relations)
from .evidence import (build_indexes, canonical_fact, ground_rule_pool, load_groundings, ns_retrieve_like, rules_by_head_relation, rules_flat, semantic_facts_v20_order)
from .rules import load_rules

MAX_DECLARED, CONTEXT_MAX, MAX_INFERRED = 8, 12, 8
COND = ["G1m", "N1m", "PLm", "PSm", "G1v", "N1v"]
SET_PRIORITY = {"ORIG": 0, "EXT": 1, "RND": 2}


def sha16(x) -> str:
    return hashlib.sha256(str(x).encode("utf-8")).hexdigest()[:16]


def incident_index(facts):
    out, inn = defaultdict(lambda: defaultdict(set)), defaultdict(lambda: defaultdict(set))
    for s, r, o in facts:
        out[s][r].add(o); inn[o][r].add(s)
    return out, inn


def onehop(entity, out, inn, removed, k: int = MAX_DECLARED):
    """Port of retrieval_onehop_tog.onehop_retrieve: every fact incident to the entity (outgoing then incoming), sorted by (relation, subject, object), deduplicated, first k."""
    facts = []
    for rel, objs in out.get(entity, {}).items():
        facts += [(entity, rel, o) for o in objs if (entity, rel, o) not in removed]
    for rel, subs in inn.get(entity, {}).items():
        facts += [(s, rel, entity) for s in subs if (s, rel, entity) not in removed]
    return sorted(set(facts), key=lambda x: (x[1], x[0], x[2]))[:k]


def fixed_context(declared, augmentation):
    """Port of evidence_conditions.fixed_context (8 declared, then augmentation up to 12 lines, then declared backfill)."""
    declared = list(dict.fromkeys(tuple(f[:3]) for f in declared))
    ctx = [(f, "DECLARED") for f in declared[:MAX_DECLARED]]; used = {f for f, _ in ctx}
    seen, aug = set(), []
    for f, lab in augmentation:
        if f not in seen:
            seen.add(f); aug.append((f, lab))
    for f, lab in aug:
        if len(ctx) >= CONTEXT_MAX:
            break
        if f not in used:
            ctx.append((f, lab)); used.add(f)
    for f in declared[MAX_DECLARED:]:
        if len(ctx) >= CONTEXT_MAX:
            break
        if f not in used:
            ctx.append((f, "DECLARED_BACKFILL")); used.add(f)
    return ctx[:CONTEXT_MAX]


def _rows_from(name, Q, origin, batch, cidx):
    out = []
    for i, q in enumerate(Q):
        out.append({"question_id": q["question_id"], "question": q["question"], "topic_entity": q["topic_entity"], "relation": q["relation"], "hard_answer": q["hard_answer"], "head": tuple(q["head"]),
                    "gold_answers": sorted(cidx.get((q["topic_entity"], q["relation"]), {q["hard_answer"]})), "origin": origin, "batch": batch, "question_source": q.get("question_source", "template")})
    return out


def build_kg(name, kg_nt, e8_csv, artifacts, n_ext=1000, n_rnd=1000, cap_rnd=300, seed=42, n_donors=3000, checkpoints=None, log=print, only=None, on_batch=None):
    art = Path(artifacts)
    log(f"[{name}] loading the semantic graph (v20 definition: no type triples, no literals)")
    facts_ordered = semantic_facts_v20_order(kg_nt); G = set(facts_ordered); out_idx, in_idx = incident_index(facts_ordered)
    rules = load_rules(e8_csv); rbr = rules_by_head_relation(rules, 0.4); rf = rules_flat(rules, 0.4)
    GR30 = load_groundings(str(art / "groundings_E2.json"))
    Qfull = json.load(open(art / "test_questions.json", encoding="utf-8")); Q100 = Qfull[:100]
    cidx = defaultdict(set)
    for s, r, o in facts_ordered:
        cidx[(s, r)].add(o)
    vrels = value_relations(facts_ordered)
    obj_by_rel, true_objs = build_truth_index(facts_ordered)
    # ---- question sets and batches --------------------------------------------------------------------------------------------------------------------------------
    sets = {"ORIG": [(0, _rows_from(name, Q100, "ORIG", 0, cidx), {canonical_fact(q["head"]) for q in Qfull})]}          # removed = ALL test heads, as v20
    pool = eligible_pool(GR30, G); sp = split_pool(pool)
    ext = extension(name, sp, cidx, n_extra=n_ext, value_relations=vrels, batch_size=100)
    ext_batches = defaultdict(list)
    for q in ext:
        ext_batches[q["batch"]].append(q)
    sets["EXT"] = [(b, _rows_from(name, qs, "EXT", b, cidx), {canonical_fact(q["head"]) for q in qs}) for b, qs in sorted(ext_batches.items())]
    used_heads = {canonical_fact(q["head"]) for q in Qfull} | {canonical_fact(q["head"]) for q in ext}
    cands = sorted(f for f in facts_ordered if f[1] not in vrels and f not in used_heads)
    rnd_heads = random.Random(f"{seed}|rnd|{name}").sample(cands, min(n_rnd, len(cands)))
    rq = [{"question_id": f"{name}_RND_{i:06d}", "question": make_question_template(name, h), "topic_entity": h[0], "relation": h[1], "hard_answer": h[2], "head": list(h), "question_source": "template"} for i, h in enumerate(rnd_heads)]
    sets["RND"] = [(1 + i // 100, _rows_from(name, rq[i:i + 100], "RND", 1 + i // 100, cidx), {tuple(q["head"]) for q in rq[i:i + 100]}) for i in range(0, len(rq), 100)]
    log(f"[{name}] sets: ORIG {len(Q100)}, EXT {len(ext)} (pool {len(pool)}), RND {len(rq)}; value relations {sorted(vrels)}")
    GR_rnd = ground_rule_pool(facts_ordered, rf, cap_rnd) if (only is None or "RND" in only) else []                                                                   # RND evidence: a larger cap (the v20 table is coupled to BRINK questions)
    # ---- contexts per batch ----------------------------------------------------------------------------------------------------------------------------------------
    records, ctx = {}, {}
    rows_all = []
    for origin in ("ORIG", "EXT", "RND"):
        if only is not None and origin not in only:
            continue
        for b, rows, removed in sets[origin]:
            GI = G - set(removed); idx = build_indexes(sorted(GI)); GR = GR_rnd if origin == "RND" else GR30
            for q in rows:
                decl = onehop(q["topic_entity"], out_idx, in_idx, set(removed))
                inf = (ns_retrieve_like(q["topic_entity"], GI, idx, GR, rbr, q["relation"], set(removed), max_facts=MAX_INFERRED, max_proofs=200, prove_budget=40) if origin == "RND"
                       else ns_retrieve_like(q["topic_entity"], GI, idx, GR, rbr, q["relation"], set(removed), max_facts=MAX_INFERRED, max_proofs=2000))
                lab = [(tuple(c["head"]), "INFERRED(conf=%.2f)" % c["pca_confidence"]) for c in inf]
                n1 = fixed_context(decl, lab); g1 = fixed_context(decl, [])
                shown = [(f, l) for f, l in n1 if l.startswith("INFERRED")]
                qid = q["question_id"]; records[qid] = {"relation": q["relation"], "topic": q["topic_entity"], "answer": q["hard_answer"], "declared": [f for f, l in n1 if l.startswith("DECLARED")], "inferred": shown}
                ctx[qid] = {"G1": g1, "N1": n1}; rows_all.append(q)
            log(f"[{name}] {origin} batch {b}: {len(rows)} questions, contexts built")
            if on_batch is not None:                                  # read-only hook (natural audit): same candidates, same removed facts as the campaign
                on_batch(origin, b, rows, set(removed), {q["question_id"]: records[q["question_id"]] for q in rows})
            if origin == "ORIG":
                GI0, idx0, removed0 = GI, idx, set(removed)
    if only is not None:
        return {"records": records, "sets": sets}                      # contexts only: no prompt is built (audit mode)
    # ---- masker, placebos -----------------------------------------------------------------------------------------------------------------------------------------
    masker = EntityMasker.from_graph(facts_ordered, extra=[v for q in rows_all for v in (q["topic_entity"], q["hard_answer"])], salt=f"nsrag-v24|{name}")
    donors = {}
    topics = sorted({(g["head"][0], g["head"][1]) for g in GR30}, key=lambda t: sha16(f"{seed}|{t}"))[:n_donors]
    for t, rel in topics:
        inf = ns_retrieve_like(t, GI0, idx0, GR30, rbr, rel, removed0, max_facts=MAX_INFERRED, max_proofs=2000)
        if inf:
            donors[f"{t}|{rel}"] = {"relation": rel, "topic": t, "answer": "", "declared": [], "inferred": [(tuple(c["head"]), "INFERRED(conf=%.2f)" % c["pca_confidence"]) for c in inf[:4]]}
    PL, PL_rows = make_placebo(records, seed=seed, donor_records=donors)
    PS, PS_rows = make_swapped_placebo(records, obj_by_rel, true_objs, seed=seed)
    pl_status = {r["qid"]: r["status"] for r in PL_rows}; ps_status = {r["qid"]: r["status"] for r in PS_rows}
    # ---- final prompts -----------------------------------------------------------------------------------------------------------------------------------------------
    names = set(masker.entities); unique, index, residual = {}, [], []
    def swap_in(n1, new):
        k, out = 0, []
        for f, l in n1:
            if l.startswith("INFERRED") and k < len(new):
                out.append((new[k][0], new[k][1])); k += 1
            else:
                out.append((f, l))
        return out
    for q in rows_all:
        qid = q["question_id"]; n1 = ctx[qid]["N1"]; has_cand = bool(records[qid]["inferred"]); hard = q["hard_answer"]
        arms = {"G1": ctx[qid]["G1"], "N1": n1}
        status = {"PL": ("n/a (no candidate)" if not has_cand else pl_status.get(qid, "missing")), "PS": ("n/a (no candidate)" if not has_cand else ps_status.get(qid, "missing"))}
        arms["PL"] = n1 if not has_cand else (swap_in(n1, PL[qid]) if qid in PL else None)
        arms["PS"] = n1 if not has_cand else (swap_in(n1, PS[qid]) if qid in PS else None)
        for cond in COND:
            arm, masked = cond[:-1], cond.endswith("m")
            c = arms.get(arm)
            if c is None:
                continue
            qtext = masker.mask_question(q["question"], [q["topic_entity"], hard]) if masked else q["question"]
            cm = [(masker.fact(f), l) for f, l in c] if masked else [(f, l) for f, l in c]
            prompt = render_prompt(qtext, cm); h = sha16(prompt); unique[h] = prompt
            hard_r = masker.pseudonym(hard) if masked else hard
            gold_r = [masker.pseudonym(g) if masked else g for g in q["gold_answers"]]
            if masked:
                dyn = qtext + "\n" + "\n".join(f"{f[0]} {f[2]}" for f, _ in cm)
                hits = _ngram_hits(dyn, names)
                if hits:
                    residual.append((qid, cond, hits[:3]))
            index.append({"kg": name, "qid": qid, "set": q["origin"], "batch": q["batch"], "cond": cond, "sha": h, "hard": hard_r, "gold": gold_r, "hard_is_value": hard in masker.literals, "relation": q["relation"],
                          "answer_in_ctx": any(hard_r in (f[0], f[2]) for f, _ in cm), "n_inferred_shown": len(records[qid]["inferred"]), "placebo_PL": status["PL"], "placebo_PS": status["PS"], "question_source": q["question_source"]})
    rep = {"kg": name, "sets": {o: sum(len(r) for _, r, _ in sets[o]) for o in sets}, "pool": len(pool), "value_relations": sorted(vrels), "cap_rnd": cap_rnd, "unique_prompts": len(unique), "prompt_index_rows": len(index),
           "residual_entity_names_in_masked_prompts": len(residual), "residual_examples": residual[:5], "entities_masked": len(masker.entities), "values_kept_in_clear": sorted(masker.literals)[:12],
           "pseudonym_spearman_with_name_rank": None, "placebo_donor_topics": len(donors)}
    by_set = {}
    for o in sets:
        qs = [q["question_id"] for _, rows, _ in sets[o] for q in rows]
        nc = sum(bool(records[q]["inferred"]) for q in qs)
        ab = sum(any(r_["answer"] in (f[0], f[2]) for f, _ in records[q]["inferred"]) for q in qs for r_ in [records[q]])
        by_set[o] = {"questions": len(qs), "with_a_candidate": nc, "answer_entity_in_a_shown_candidate": ab,
                     "PL_built": sum(pl_status.get(q) == "ok" for q in qs), "PS_built": sum(ps_status.get(q) == "ok" for q in qs), "PL_excluded": sum(str(pl_status.get(q, "")).startswith("EXCLUDED") for q in qs),
                     "PS_excluded": sum(str(ps_status.get(q, "")).startswith("EXCLUDED") for q in qs), "value_answers": sum(records[q]["answer"] in masker.literals for q in qs)}
    rep["by_set"] = by_set
    # one-hop declared contexts and evidence compared with the recorded v20 contexts (ORIG)
    if checkpoints:
        import glob
        cell = sorted(glob.glob(f"{checkpoints}/*/{name}/onehop/E2_*.jsonl"))
        if cell:
            rec = {json.loads(l)["question_id"]: json.loads(l) for l in open(cell[0], encoding="utf-8")}
            same_decl = same_full = n = 0
            for q in Q100:
                r = rec.get(q["question_id"])
                if r is None:
                    continue
                n += 1; mine = ctx[q["question_id"]]["N1"]; theirs = [(tuple(f), l) for f, l in r["context_facts"]]
                same_decl += [x for x in mine if x[1].startswith("DECLARED")] == [x for x in theirs if x[1].startswith("DECLARED")]; same_full += mine == theirs
            rep["equivalence_with_recorded_v20_onehop_E2"] = {"cell": cell[0].split("v20/")[-1], "questions": n, "declared_context_identical": same_decl, "full_context_identical": same_full}
    return {"report": rep, "unique": unique, "index": index, "residual": residual}


def write_build(res, out_dir):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True); name = res["report"]["kg"]
    with open(out / f"unique_prompts_{name}.jsonl", "w", encoding="utf-8") as f:
        for h, p in res["unique"].items():
            f.write(json.dumps({"sha": h, "prompt": p}, ensure_ascii=False) + "\n")
    with open(out / f"prompt_index_{name}.jsonl", "w", encoding="utf-8") as f:
        for r in res["index"]:
            f.write(json.dumps(r, ensure_ascii=False) + "\n")
    (out / f"BUILD_REPORT_{name}.json").write_text(json.dumps(res["report"], indent=1, ensure_ascii=False))
