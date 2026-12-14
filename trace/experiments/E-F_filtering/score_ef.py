#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-F : scorer (aucun LLM, aucun graphe). Meme mesure que score_campaign.py : Hits@Hard = int(norm(hard) in parse(response)), norm et parse de nsrag.v24_analysis, inchanges ;
hard = champ 'hard' des lignes de prompt_index_<KG>.jsonl dont cond finit par 'm' (masque).
Bras : N1 (prompt fige, reponse de campagne), SF et SFP (reponse de campagne si le sha y figure, sinon ef_answers). Controle bloquant (code 2) : le hit N1 recalcule doit egaler le hit de SCORES_<KG>.csv pour chaque question de la strate ; toute reponse manquante.
Usage : python3 -I score_ef.py --kg K --frozen-dir G6_OUT_v77 --ef-dir EF_AUDIT_v121/K --campaign-dir CAMPAIGN_OUT_v78 --ef-answers EF_RUN --build BUILD_DIR --scores SCORES_K.csv --nsrag-pkg PKG --backbone NAME --out DIR
Sortie : EF_SCORES_<KG>.csv (kg,backbone,qid,arm,score) pour ef_analyze.py ; EF_SCORING_REPORT_<KG>.json
"""
import argparse, csv, json, os, sys, hashlib

def main():
    ap = argparse.ArgumentParser()
    for k in ("kg", "frozen-dir", "ef-dir", "campaign-dir", "ef-answers", "build", "scores", "nsrag-pkg", "backbone", "out"): ap.add_argument("--" + k, required=True)
    a = ap.parse_args(); kg = a.kg
    sys.path.insert(0, a.nsrag_pkg); from nsrag.v24_analysis import norm, parse
    resp = {}
    for p in (os.path.join(a.campaign_dir, f"campaign_answers_{kg}.jsonl"), os.path.join(a.ef_answers, f"ef_answers_{kg}.jsonl")):
        if os.path.exists(p):
            for l in open(p, encoding="utf-8"):
                if l.strip():
                    r = json.loads(l)
                    if r["sha"] in resp and resp[r["sha"]]["response"] != r["response"]: sys.exit(2)
                    resp[r["sha"]] = r
    hard = {}
    for l in open(os.path.join(a.build, f"prompt_index_{kg}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if str(r["cond"])[-1:] == "m": hard.setdefault(r["qid"], r["hard"])
    n1 = {}
    for l in open(os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"), encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            if r["vis"] == "m" and r["arm"] == "N1": n1[r["qid"]] = r["sha"]
    sc = {r["qid"]: r for r in csv.DictReader(open(a.scores, encoding="utf-8")) if r["arm"] == "N1" and r["vis"] == "m"}
    efp = {(r["qid"], r["arm"]): r["sha"] for r in map(json.loads, open(os.path.join(a.ef_dir, f"ef_prompts_{kg}.jsonl"), encoding="utf-8"))}
    strat = json.load(open(os.path.join(a.ef_dir, f"ef_stratum_qids_{kg}.json")))
    hit = lambda q, h: int(norm(hard[q]) in parse(str(resp[h]["response"] or "")))
    rows, miss, n1_mismatch = [], [], 0
    for q in sorted(strat):
        if n1[q] not in resp: miss.append((q, "N1")); continue
        h1 = hit(q, n1[q]); n1_mismatch += int(str(h1) != sc[q]["hit"]); rows.append((q, "N1", h1))
        for arm in ("SF", "SFP"):
            h = efp.get((q, arm))
            if h is None: continue
            if h not in resp: miss.append((q, arm)); continue
            rows.append((q, arm, hit(q, h)))
    os.makedirs(a.out, exist_ok=True)
    with open(os.path.join(a.out, f"EF_SCORES_{kg}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["kg", "backbone", "qid", "arm", "score"])
        for q, arm, h in rows: w.writerow([kg, a.backbone, q, arm, h])
    rep = {"kg": kg, "backbone": a.backbone, "lignes": len(rows), "reponses_manquantes": len(miss), "manquantes_exemples": miss[:5], "N1_hit_recalcule_different_de_SCORES": n1_mismatch,
           "scores_sha256": hashlib.sha256(open(a.scores, "rb").read()).hexdigest()}
    json.dump(rep, open(os.path.join(a.out, f"EF_SCORING_REPORT_{kg}.json"), "w"), indent=1, ensure_ascii=False); print(json.dumps(rep, indent=1, ensure_ascii=False))
    sys.exit(2 if miss or n1_mismatch else 0)

if __name__ == "__main__":
    main()
