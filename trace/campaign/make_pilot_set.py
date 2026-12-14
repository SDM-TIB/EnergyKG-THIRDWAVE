#!/usr/bin/env python3
"""Build the pilot prompt files (protocol v1.5 par.16.3). NO LLM CALL. Usage:
  python3 make_pilot_set.py G6_OUT_DIR OUT_DIR [--with-v] [--arms=G0,O,G1v24,N1v24]
Rule (frozen): random.Random(f"42|pilot|{KG}").sample(sorted(qids of ORIG+EXT+RND), 50); all ACTIVE arms
(G1,N1,PL,PS,SA,SP; vis 'm' primary, vis 'v' only with --with-v). Prompts are copied VERBATIM from ic_prompts_<KG>.jsonl:
the model must receive exactly these strings. Checks: sha == sha256(prompt)[:16], v1.4 label text present, no 'CONFLICTING'."""
import json, sys, os, random, hashlib, collections
g6, out = os.path.expanduser(sys.argv[1]), os.path.expanduser(sys.argv[2]); withv = "--with-v" in sys.argv
ARMS = next((set(a.split("=", 1)[1].split(",")) for a in sys.argv if a.startswith("--arms=")), None)   # A2: e.g. --arms=G0,O,G1v24,N1v24 (same 50 qids per KG, restricted to these arms)
os.makedirs(out, exist_ok=True); summary = {}
for kg in ("FrenchRoyalty", "YAGO3-10", "DB100K"):
    rows = [json.loads(l) for l in open(f"{g6}/ic_prompts_{kg}.jsonl", encoding="utf-8")]
    BRIDGE = ("G1v24", "N1v24")      # A2 bridge arms carry the ORIGINAL v24 system text (CONFLICTING wording) by design
    def text_ok(r):
        if r["arm"] in BRIDGE: return "CONFLICTING means it induced a new violation" in r["prompt"] and "VIOLATES_SHAPE_AS_WRITTEN" not in r["prompt"]
        return "CONFLICTING" not in r["prompt"] and "VIOLATES_SHAPE_AS_WRITTEN" in r["prompt"] and "not a truth claim" in r["prompt"]
    bad = [r["qid"] for r in rows if hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] != r["sha"] or not text_ok(r)]
    assert not bad, f"{kg}: prompt integrity failed for {len(bad)} rows, e.g. {bad[:3]}"
    qids = sorted({r["qid"] for r in rows}); pilot = set(random.Random(f"42|pilot|{kg}").sample(qids, 50))
    keep = [r for r in rows if r["qid"] in pilot and (withv or r["vis"] == "m") and (ARMS is None or r["arm"] in ARMS)]
    keep.sort(key=lambda r: (r["qid"], r["arm"], r["vis"]))
    with open(f"{out}/pilot_prompts_{kg}.jsonl", "w", encoding="utf-8") as o:
        for r in keep: o.write(json.dumps(r, ensure_ascii=False) + "\n")
    summary[kg] = {"qids_total": len(qids), "pilot_qids": 50, "prompts": len(keep), "by_arm": dict(collections.Counter(r["arm"] for r in keep)),
                   "file_sha256": hashlib.sha256(open(f"{out}/pilot_prompts_{kg}.jsonl", "rb").read()).hexdigest()}
json.dump(summary, open(f"{out}/PILOT_SET_SUMMARY.json", "w"), indent=1); print(json.dumps(summary, indent=1))
