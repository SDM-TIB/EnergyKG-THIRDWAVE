#!/usr/bin/env python3
"""Bridge between the two studies: preliminary onehop E2 minus E1 against frozen ONEHOP N1 minus G1, on the 100 ORIG questions.

Written in December 2026 to recompute this comparison from archived files; it was not part
of the frozen campaign. That the 100 ORIG questions are the same in both studies is checked by
gate G-c (freeze_v1.5/02_entrees/L3_G-c_20261122T142518Z.tar.gz).

Usage:
    python3 -I bridge_preliminary_frozen.py RESULTS_DIR SCORING_QWEN SCORING_LLAMA STRATA_DIR
RESULTS_DIR    folder with CAMPAIGN_A_MASTER_RESULTS.csv and CAMPAIGN_B_MASTER_RESULTS.csv (preliminary/results/ of this branch)
SCORING_QWEN   folder SCORING_v79 (SCORES_<KG>.csv, frozen campaign, Qwen)
SCORING_LLAMA  folder SCORING_R1 (SCORES_<KG>.csv, Llama)
STRATA_DIR     folder with RQ2v2_per_question_<KG>.csv (column set = ORIG, EXT or RND)
Prints one JSON object: per graph and reader, E2 minus E1 (campaigns A and B, onehop) and N1 minus G1 (ORIG, masked).
"""
import csv
import json
import os
import sys

KGS = ["FrenchRoyalty", "YAGO3-10", "DB100K"]


def preliminary(results):
    out = {}
    for camp, col in (("A", "condition"), ("B", "cond")):
        d = {}
        with open(os.path.join(results, f"CAMPAIGN_{camp}_MASTER_RESULTS.csv"), newline="") as f:
            for r in csv.DictReader(f):
                if r["retriever"].lower() == "onehop":
                    d[(r["dataset"], r["model_id"].split("-")[0][:5], r[col][:2])] = float(r["hits_hard"])
        for (kg, model, cond) in list(d):
            if cond == "E2":
                out.setdefault(kg, {}).setdefault(model, {})[f"E2-E1_{camp}"] = round(d[(kg, model, "E2")] - d[(kg, model, "E1")], 3)
    return out


def frozen(scoring, strata, kg):
    with open(os.path.join(strata, f"RQ2v2_per_question_{kg}.csv"), newline="") as f:
        orig = {r["qid"] for r in csv.DictReader(f) if r["set"] == "ORIG"}
    hits = {"G1": [], "N1": []}
    with open(os.path.join(scoring, f"SCORES_{kg}.csv"), newline="") as f:
        for r in csv.DictReader(f):
            if r["qid"] in orig and r["vis"] == "m" and r["arm"] in hits:
                hits[r["arm"]].append(int(r["hit"]))
    assert len(hits["G1"]) == len(hits["N1"]) == len(orig) == 100, (kg, len(orig), len(hits["G1"]), len(hits["N1"]))
    return round(sum(hits["N1"]) / 100 - sum(hits["G1"]) / 100, 3)


def main():
    results, sq, sl, strata = sys.argv[1:5]
    pre = preliminary(results)
    res = {}
    for kg in KGS:
        res[kg] = {
            "Qwen": {**pre[kg]["Qwen2"], "N1-G1_ORIG": frozen(sq, strata, kg)},
            "Llama": {**pre[kg]["Llama"], "N1-G1_ORIG": frozen(sl, strata, kg)},
        }
    print(json.dumps(res, indent=1))


if __name__ == "__main__":
    main()
