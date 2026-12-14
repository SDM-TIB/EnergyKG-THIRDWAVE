#!/usr/bin/env python3
"""Semantic stratum (qids with >=1 candidate flagged by a covered shape) on EXT and RND, with the EXACT v24 candidate generator (MAX_INFERRED=8, v24 groundings/caps). No LLM.
Usage: python3 run_semantic_strata_ext_rnd.py NSRAG_PKG CONFIG OUT_DIR KG [SETS=EXT,RND]
Config: audit_g3_g5_config.json (graph, rules, shapes, historical_groundings; n_ext/n_rnd optional; cap_rnd optional)."""
import sys, json
from pathlib import Path
pkg, cfg, out, kg = sys.argv[1:5]
sets = tuple(sys.argv[5].split(",")) if len(sys.argv) > 5 else ("EXT", "RND")
sys.path.insert(0, pkg)
from nsrag.natural_audit import natural_audit, write_audit
C = json.load(open(cfg)); k = C["kgs"][kg]
cap = k.get("cap_rnd", {"FrenchRoyalty": 300, "YAGO3-10": 300, "DB100K": 100}[kg])
art = str(Path(k["historical_groundings"]).parent)
summary, df = natural_audit(kg, k["graph"], k["rules"], art, k["shapes"], only=sets, n_ext=k.get("n_ext", 1000), n_rnd=k.get("n_rnd", 1000), cap_rnd=cap, shape=None)
write_audit(summary, df, out, kg)
res = {}
for o in sets:
    c = df[(df["set"] == o) & (df["rank"] >= 0)]
    res[o] = {"questions": int(df[df["set"] == o].qid.nunique()), "questions_with_candidate": int(c.qid.nunique()),
              "semantic_stratum_qids_with_flagged_candidate": int(c[c.flagged].qid.nunique()),
              "flagged_by_shape": summary[o]["flagged_by_shape"], "k_min": C.get("k_min", 20)}
json.dump(res, open(Path(out) / f"SEMANTIC_STRATA_{kg}.json", "w"), indent=1); print(kg, json.dumps(res))
