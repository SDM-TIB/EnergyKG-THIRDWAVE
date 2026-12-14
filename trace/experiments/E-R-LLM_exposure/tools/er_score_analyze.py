#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-R-LLM : score et analyse exploratoire (aucun LLM, aucun graphe).
Hits@Hard = int(norm(hard) in parse(reponse)), norm et parse de nsrag.v24_analysis (inchanges) ; hard = champ 'hard' de prompt_index (conditions masquees).
Bras figes (G1, N1, SA, SP) : hit lu dans SCORES_<KG>.csv du lecteur. Cle (question, sha) : un meme prompt peut servir deux questions. Bras nouveaux (G1R, N1R, SAR, SPR) : reponse de la campagne si le sha y figure (le hit de SCORES est alors repris
et doit egaler le hit recalcule), sinon reponse de ef_answers_<KG>.jsonl (run_ef.py).
Contrastes apparies par question (descriptifs, exploratoires, sans correction multiple) :
  R0 = G1R - G1 (toutes les questions)            effet du retriever sans candidat
  R1 = N1R - G1R (toutes les questions)           apport des candidats sous le second retriever
  R2 = SAR - N1R (questions exposees : SA != N1)  statut affiche, homologue de C1
  R3 = SAR - SPR (strate signalee, 165 sur FR)    contenu du statut, homologue de C4
  rappel : C1' = SA - N1 et C4' = SA - SP recalcules sur les memes populations, retriever de la campagne
Statistiques : moyenne ; bootstrap apparie percentile 10 000, graine 42, I90 et I95 ; permutation par changement de signe bilaterale, 10 000, graine 42 ;
lecture : DIFFERENT si p < 0,05 et I95 excluant 0 ; EQUIVALENT si I90 dans [-0,03 ; +0,03] ; sinon INCONCLUSIVE. Exploratoire : aucune autorisation de revendication.
Porte bloquante (code 2) : reponse manquante ; hit recalcule different de SCORES pour un sha de campagne.
Usage : python3 -I er_score_analyze.py --kg K --prompts ER_PROMPTS/K/ef_prompts_K.jsonl --answers EF_RUN/ef_answers_K.jsonl --scores SCORES_K.csv
        --frozen-dir G6_OUT_v77 --build BUILD --nsrag-pkg nsrag_v22 --reader NAME --out OUT [--campaign-answers campaign_answers_K.jsonl] [--flagged-qids ef_stratum_qids_K.json]
"""
import argparse, csv, hashlib, json, os, random, sys


def stats(d, B=10000, seed=42, delta=0.03):
    n = len(d)
    if n == 0: return {"n": 0}
    m = sum(d) / n; rng = random.Random(seed)
    bs = sorted(sum(d[rng.randrange(n)] for _ in range(n)) / n for _ in range(B))
    q = lambda a: bs[min(B - 1, max(0, int(round(a * (B - 1)))))]
    nz = [x for x in d if x != 0]; obs = abs(sum(nz)); rng2 = random.Random(seed); ge = 0
    for _ in range(B):
        if abs(sum(x if rng2.random() < 0.5 else -x for x in nz)) >= obs - 1e-12: ge += 1
    p = (ge + 1) / (B + 1) if nz else 1.0
    i90, i95 = (q(0.05), q(0.95)), (q(0.025), q(0.975))
    lab = "DIFFERENT" if (p < 0.05 and (i95[0] > 0 or i95[1] < 0)) else ("EQUIVALENT" if (-delta <= i90[0] and i90[1] <= delta) else "INCONCLUSIVE")
    return {"n": n, "moyenne": round(m, 4), "I90": [round(i90[0], 4), round(i90[1], 4)], "I95": [round(i95[0], 4), round(i95[1], 4)], "p_bilateral": round(p, 4),
            "discordantes": len(nz), "gagnees": sum(x > 0 for x in nz), "perdues": sum(x < 0 for x in nz), "lecture": lab}


def main():
    ap = argparse.ArgumentParser()
    for k in ("kg", "prompts", "answers", "scores", "frozen-dir", "build", "nsrag-pkg", "reader", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--campaign-answers", default=None); ap.add_argument("--flagged-qids", default=None)
    a = ap.parse_args(); kg = a.kg
    sys.path.insert(0, a.nsrag_pkg); from nsrag.v24_analysis import norm, parse
    hard = {}
    for l in open(os.path.join(a.build, f"prompt_index_{kg}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if str(r["cond"]).endswith("m"): hard.setdefault(r["qid"], r["hard"])
    sc = {(r["qid"], r["arm"]): r for r in csv.DictReader(open(a.scores, encoding="utf-8")) if r["vis"] == "m"}
    by_sha = {(r["qid"], r["sha"]): int(r["hit"]) for r in sc.values()}   # cle (question, sha) : un meme prompt peut servir deux questions de reponses differentes
    fro = {}
    for l in open(os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r["vis"] == "m": fro[(r["qid"], r["arm"])] = r["sha"]
    resp = {}
    for p in [x for x in (a.campaign_answers, a.answers) if x and os.path.exists(x)]:
        for l in open(p, encoding="utf-8"):
            if l.strip():
                r = json.loads(l); resp[r["sha"]] = r["response"]
    hit = lambda q, s: int(norm(hard[q]) in parse(str(resp[s] or "")))
    H, miss, mism = {}, [], 0
    for (q, arm), r in sc.items():
        if arm in ("G1", "N1", "SA", "SP"): H[(q, arm)] = int(r["hit"])
    rows = [json.loads(l) for l in open(a.prompts, encoding="utf-8") if l.strip()]
    for r in rows:
        q, arm, s = r["qid"], r["arm"], r["sha"]
        if hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] != s: sys.exit("REFUSE : prompt altere")
        if (q, s) in by_sha:
            H[(q, arm)] = by_sha[(q, s)]
            if s in resp and hit(q, s) != by_sha[(q, s)]: mism += 1
        elif s in resp: H[(q, arm)] = hit(q, s)
        else: miss.append((q, arm))
    qs = sorted({r["qid"] for r in rows})
    exposed = [q for q in qs if fro.get((q, "SA")) != fro.get((q, "N1"))]
    flagged = json.load(open(a.flagged_qids)) if a.flagged_qids else []
    def diff(x, y, pop): return [H[(q, x)] - H[(q, y)] for q in pop if (q, x) in H and (q, y) in H]
    res = {"kg": kg, "lecteur": a.reader, "statut": "exploratoire, descriptif ; aucune revendication confirmatoire",
           "reponses_manquantes": len(miss), "exemples_manquantes": miss[:5], "hit_campagne_different": mism,
           "hits_par_bras": {b: sum(H.get((q, b), 0) for q in qs) for b in ("G1", "N1", "SA", "SP", "G1R", "N1R", "SAR", "SPR")}, "questions": len(qs),
           "populations": {"toutes": len(qs), "exposees_SA_ne_N1": len(exposed), "strate_signalee": len(flagged)},
           "contrastes": {"R0 G1R-G1": stats(diff("G1R", "G1", qs)), "R1 N1R-G1R": stats(diff("N1R", "G1R", qs)), "R2 SAR-N1R (exposees)": stats(diff("SAR", "N1R", exposed)),
                          "R3 SAR-SPR (signalee)": stats(diff("SAR", "SPR", flagged)), "C1' SA-N1 (exposees)": stats(diff("SA", "N1", exposed)), "C4' SA-SP (signalee)": stats(diff("SA", "SP", flagged)),
                          "rappel N1-G1": stats(diff("N1", "G1", qs))},
           "entrees_sha256": {k: hashlib.sha256(open(v, "rb").read()).hexdigest() for k, v in (("prompts", a.prompts), ("scores", a.scores), ("answers", a.answers)) if os.path.exists(v)}}
    os.makedirs(a.out, exist_ok=True); tag = a.reader.replace("/", "_")
    with open(os.path.join(a.out, f"ER_SCORES_{kg}_{tag}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.writer(f); w.writerow(["kg", "reader", "qid", "arm", "hit"])
        for (q, b), h in sorted(H.items()):
            if q in set(qs): w.writerow([kg, a.reader, q, b, h])
    json.dump(res, open(os.path.join(a.out, f"ER_ANALYSIS_{kg}_{tag}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(res, indent=1, ensure_ascii=False))
    sys.exit(2 if miss or mism else 0)


if __name__ == "__main__":
    main()
