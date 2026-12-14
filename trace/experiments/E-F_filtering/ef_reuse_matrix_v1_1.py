#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-F : matrice de provenance et de reutilisation (lecture seule, aucun LLM).
Pour chaque question de la strate : sha N1 (prompt fige v77, vis m), presence de la reponse N1 dans campaign_answers, ligne N1 de SCORES ;
pour SF et SFP : sha, presence d'une reponse deja archivee pour ce sha (meme prompt, meme configuration), sinon "A_REPONDRE".
Controles bloquants (code 2) : N1 absent des prompts figes, de campaign_answers ou de SCORES ; sha de SCORES different de celui du prompt N1. n_answers (nombre d'items extraits par parse() de la reponse, score_campaign.py) est descriptif : ce n'est pas un nombre de repetitions.
Usage : python3 -I ef_reuse_matrix.py --kg K --frozen-dir G6_OUT_v77 --ef-dir <dossier du constructeur pour K> --campaign-dir CAMPAIGN_OUT_v78 --scores SCORES_K.csv --out OUT_DIR
"""
import argparse, csv, json, os, sys, hashlib, collections

def main():
    ap = argparse.ArgumentParser()
    for a in ("kg", "frozen-dir", "ef-dir", "campaign-dir", "scores", "out"): ap.add_argument("--" + a, required=True)
    a = ap.parse_args(); kg = a.kg
    frozen = {}
    for l in open(os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"), encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            if r["vis"] == "m": frozen[(r["qid"], r["arm"])] = r["sha"]
    ans = collections.Counter(json.loads(l)["sha"] for l in open(os.path.join(a.campaign_dir, f"campaign_answers_{kg}.jsonl"), encoding="utf-8") if l.strip())
    sc = {}
    for r in csv.DictReader(open(a.scores, encoding="utf-8")):
        if r["vis"] == "m": sc[(r["qid"], r["arm"])] = r
    strat = json.load(open(os.path.join(a.ef_dir, f"ef_stratum_qids_{kg}.json")))
    nop = set(json.load(open(os.path.join(a.ef_dir, f"EF_PROMPT_AUDIT_{kg}.json")))["questions_without_placebo"])
    efp = {(r["qid"], r["arm"]): r["sha"] for r in map(json.loads, open(os.path.join(a.ef_dir, f"ef_prompts_{kg}.jsonl"), encoding="utf-8"))}
    rows, errs, torun = [], collections.Counter(), {}
    for q in sorted(strat):
        n1 = frozen.get((q, "N1")); s = sc.get((q, "N1"))
        row = {"qid": q, "in_S_star": q not in nop, "N1_sha": n1, "N1_answered": bool(n1 and n1 in ans), "N1_in_scores": s is not None,
               "N1_scores_sha_equal": bool(s and s["sha"] == n1), "N1_n_answers": s["n_answers"] if s else "", "N1_hit": s["hit"] if s else ""}
        if not n1: errs["N1_absent_des_prompts"] += 1
        elif n1 not in ans: errs["N1_sans_reponse"] += 1
        if s is None: errs["N1_absent_de_SCORES"] += 1
        else:
            if s["sha"] != n1: errs["sha_SCORES_different"] += 1
        for arm in ("SF", "SFP"):
            h = efp.get((q, arm)); row[arm + "_sha"] = h or ""
            row[arm + "_status"] = "SANS_PLACEBO" if h is None else ("REPONSE_EXISTANTE" if h in ans else "A_REPONDRE")
            if h is not None and h not in ans: torun[h] = torun.get(h, []) + [(q, arm)]
        rows.append(row)
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, f"EF_REUSE_MATRIX_{kg}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
    rep = {"kg": kg, "strate": len(strat), "S_star": sum(r["in_S_star"] for r in rows), "N1_repondus": sum(r["N1_answered"] for r in rows),
           "SF_reponse_existante": sum(r["SF_status"] == "REPONSE_EXISTANTE" for r in rows), "SF_a_repondre": sum(r["SF_status"] == "A_REPONDRE" for r in rows),
           "SFP_reponse_existante": sum(r["SFP_status"] == "REPONSE_EXISTANTE" for r in rows), "SFP_a_repondre": sum(r["SFP_status"] == "A_REPONDRE" for r in rows),
           "sha_distincts_a_repondre": len(torun), "erreurs_bloquantes": dict(errs)}
    json.dump(rep, open(os.path.join(a.out, f"EF_REUSE_REPORT_{kg}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    sys.exit(2 if errs else 0)

if __name__ == "__main__":
    main()
