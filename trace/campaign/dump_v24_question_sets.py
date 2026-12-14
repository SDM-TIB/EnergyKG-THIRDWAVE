#!/usr/bin/env python3
"""Regenerate the v24 question sets (ORIG/EXT/RND) WITHOUT contexts and WITHOUT any LLM call.
Replicates build_kg() lines 'question sets and batches' exactly (same functions, seed 42), then writes
questions_<ORIGIN>.json per KG (with head, batch, question_source) + checks against v24 prompt_index.
Usage: python3 dump_v24_question_sets.py NSRAG_PKG CONFIG OUT_DIR V24_BUILD_DIR [KG1,KG2]
CONFIG = audit_g3_g5_config.json (graph/rules/historical_groundings per KG; optional n_ext/n_rnd keys)."""
import sys, json, random
from pathlib import Path
from collections import defaultdict
pkg, cfg, out, build = sys.argv[1:5]
only_kg = sys.argv[5].split(",") if len(sys.argv) > 5 else None
sys.path.insert(0, pkg)
from nsrag import v24 as V
C = json.load(open(cfg)); out = Path(out); out.mkdir(parents=True, exist_ok=True)
N = {"FrenchRoyalty": (31, 1000), "YAGO3-10": (60, 400), "DB100K": (1000, 1000)}   # built counts from v24 BUILD_REPORTs (EXT, RND)
rep = {}
for name, kc in C["kgs"].items() if "kgs" in C else C.items():
    if not isinstance(kc, dict) or "graph" not in kc or (only_kg and name not in only_kg):
        continue
    art = Path(kc["historical_groundings"]).parent
    facts = V.semantic_facts_v20_order(kc["graph"]); G = set(facts)
    Qfull = json.load(open(art / "test_questions.json", encoding="utf-8")); Q100 = Qfull[:100]
    cidx = defaultdict(set)
    for s, r, o in facts: cidx[(s, r)].add(o)
    vrels = V.value_relations(facts)
    GR30 = V.load_groundings(str(art / "groundings_E2.json"))
    pool = V.eligible_pool(GR30, G); sp = V.split_pool(pool)
    n_ext, n_rnd = kc.get("n_ext", 1000), kc.get("n_rnd", 1000)
    ext = V.extension(name, sp, cidx, n_extra=n_ext, value_relations=vrels, batch_size=100)
    used = {V.canonical_fact(q["head"]) for q in Qfull} | {V.canonical_fact(q["head"]) for q in ext}
    cands = sorted(f for f in facts if f[1] not in vrels and f not in used)
    rh = random.Random(f"42|rnd|{name}").sample(cands, min(n_rnd, len(cands)))
    rq = [{"question_id": f"{name}_RND_{i:06d}", "question": V.make_question_template(name, h), "topic_entity": h[0], "relation": h[1],
           "hard_answer": h[2], "head": list(h), "question_source": "template", "batch": 1 + i // 100} for i, h in enumerate(rh)]
    sets = {"ORIG": [dict(q, batch=0, origin="ORIG") for q in Qfull],   # Qfull: ALL test heads are removed for ORIG; first 100 are asked
            "EXT": [dict(q, origin="EXT") for q in ext], "RND": [dict(q, origin="RND") for q in rq]}
    for o, qs in sets.items():
        for q in qs:
            q["gold_answers"] = sorted(cidx.get((q["topic_entity"], q["relation"]), {q["hard_answer"]}))
            q["asked"] = (o != "ORIG") or q["question_id"] in {x["question_id"] for x in Q100}
        json.dump(qs, open(out / f"questions_{o}_{name}.json", "w", encoding="utf-8"), ensure_ascii=False, indent=1, default=list)
    # check vs v24 prompt index
    idx = defaultdict(set)
    ip = Path(build) / f"prompt_index_{name}.jsonl"
    if ip.exists():
        for l in open(ip, encoding="utf-8"):
            r = json.loads(l); idx[r["set"]].add(r["qid"])
    rep[name] = {"vrels": sorted(vrels), "pool": len(pool), "counts": {o: len(qs) for o, qs in sets.items()},
                 "asked_counts": {o: sum(q["asked"] for q in qs) for o, qs in sets.items()},
                 "qid_match_index": {o: (idx[o] == {q["question_id"] for q in sets[o] if q["asked"]}) if idx else None for o in sets},
                 "index_counts": {o: len(v) for o, v in idx.items()},
                 "heads_overlap": {"ORIG&EXT": len({V.canonical_fact(q["head"]) for q in sets["ORIG"]} & {V.canonical_fact(q["head"]) for q in sets["EXT"]}),
                                   "ORIG&RND": len({V.canonical_fact(q["head"]) for q in sets["ORIG"]} & {V.canonical_fact(q["head"]) for q in sets["RND"]}),
                                   "EXT&RND": len({V.canonical_fact(q["head"]) for q in sets["EXT"]} & {V.canonical_fact(q["head"]) for q in sets["RND"]})}}
    print(name, json.dumps(rep[name]))
json.dump(rep, open(out / "dump_report.json", "w"), indent=1)
