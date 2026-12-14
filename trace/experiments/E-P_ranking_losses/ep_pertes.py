#!/usr/bin/env python3
"""E-P (aucun LLM, descriptif) : ou se perdent les reponses retirees du voisinage par l'incompletude ?
Jointure, par qid, de RQ2v2_per_question_<KG>.csv (rejeu du generateur v24 : liste produite <= 8, liste etendue, lignes montrees)
et de ED_DISPO_QUESTIONS_<KG>.csv (disponibilite dans le voisinage a un saut, sans budget).
Portes : memes qid ; answer_in_G1 (RQ2v2) == expo_G1 (E-D) pour chaque question ; reintroductions = 62 / 3 / 72.
Etapes exclusives, pour l'entite reponse : montree | dans les 8 produits mais coupee par les 12 lignes | prouvee hors des 8 (liste etendue) | dans aucun candidat prouve de la liste etendue.
Usage : python3 -I ep_pertes.py --rq2 RQ2v2_per_question_KG.csv --ed ED_DISPO_QUESTIONS_KG.csv --kg KG --out OUT
"""
import argparse, csv, hashlib, json, os, sys
from collections import Counter
EXP_R = {"FrenchRoyalty": 62, "YAGO3-10": 3, "DB100K": 72}
sha = lambda p: hashlib.sha256(open(p, "rb").read()).hexdigest()
ap = argparse.ArgumentParser()
for k in ("rq2", "ed", "kg", "out"): ap.add_argument("--" + k, required=True)
a = ap.parse_args(); os.makedirs(a.out, exist_ok=True)
R = {r["qid"]: r for r in csv.DictReader(open(a.rq2, encoding="utf-8"))}
D = {r["qid"]: r for r in csv.DictReader(open(a.ed, encoding="utf-8"))}
bad_ids = sorted(set(R) ^ set(D)); bad_g1 = [q for q in R if q in D and int(R[q]["answer_in_G1"]) != int(D[q]["expo_G1"])]
nre = sum(int(r["answer_reintroduced"]) for r in R.values())
ok = not bad_ids and not bad_g1 and nre == EXP_R.get(a.kg)
def stage(r):
    if int(r["answer_in_shown_candidate"]): return "1_montree"
    if int(r["answer_in_produced_candidate"]): return "2_produite_coupee_12_lignes"
    rk = r.get("answer_rank_in_produced_ext") or ""
    if rk.strip(): return "3_prouvee_hors_des_8"
    return "4_aucun_candidat_prouve" if int(r["n_produced_ext"] or 0) > 0 else "5_aucun_candidat_du_tout"
rows, res = [], {}
for pop, cond in (("perdue_incompletude", lambda q: D[q]["dispo_G1"] == "0"), ("disponible_coupee_budget", lambda q: D[q]["dispo_G1"] == "1" and D[q]["expo_G1"] == "0")):
    qs = sorted(q for q in R if q in D and cond(q))
    c = Counter(stage(R[q]) for q in qs)
    res[pop] = {"questions": len(qs), "etapes": dict(sorted(c.items())), "par_lot": {s: dict(sorted(Counter(stage(R[q]) for q in qs if R[q]["set"] == s).items())) for s in ("ORIG", "EXT", "RND")}}
    rows += [{"kg": a.kg, "qid": q, "set": R[q]["set"], "population": pop, "etape": stage(R[q]), "n_produced": R[q]["n_produced"], "n_produced_ext": R[q]["n_produced_ext"],
              "answer_rank_in_produced_ext": R[q]["answer_rank_in_produced_ext"], "E_effective": R[q]["E_effective"]} for q in qs]
rep = {"kg": a.kg, "statut": "descriptif, sans LLM ; porte " + ("PASSEE" if ok else "ECHOUEE"),
       "portes": {"qid_non_apparies": len(bad_ids), "answer_in_G1_differents": len(bad_g1), "exemples": bad_g1[:5], "reintroductions": nre, "attendu": EXP_R.get(a.kg)},
       "resultats": res, "entrees_sha256": {"rq2": sha(a.rq2), "ed": sha(a.ed), "ep_pertes.py": sha(__file__)}}
json.dump(rep, open(os.path.join(a.out, f"EP_PERTES_{a.kg}.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
with open(os.path.join(a.out, f"EP_PERTES_QUESTIONS_{a.kg}.csv"), "w", newline="", encoding="utf-8") as f:
    w = csv.DictWriter(f, fieldnames=list(rows[0])); w.writeheader(); w.writerows(rows)
print(json.dumps(rep, indent=1, ensure_ascii=False)); sys.exit(0 if ok else 2)
