#!/usr/bin/env python3
"""E-R-LLM2 : correction de Holm par famille fixee avant execution (protocole v1.3 §6.2), par lecteur. AUCUN LLM.
Familles (Hits@Hard) : F-R0, F-R1, F-R2 ; chacune contient exactement les 5 cellules prevues ci-dessous, quels que soient les resultats.
Cellule absente (non executee ou exclue par la regle d'arret) : p = 1, etat NOT_RUN ; la correction porte toujours sur 5 valeurs.
FrenchRoyalty/RELFIRST (E-R-LLM, gel v1.5) n'entre dans aucune famille. R0c, I et R3 : descriptifs.
Etats (protocole v1.3 §6.2) : SUPPORTED, SUPPORTED_WITHIN_INHERITED_MARGIN, WITHIN_INHERITED_MARGIN, INCONCLUSIVE, NOT_RUN.
La marge 0,03 est heritee de v1.5 (fixee apres les resultats de Qwen) : repere descriptif, aucune preuve d'equivalence.
Usage : python3 -I er2_family.py OUT.json ER2_ANALYSIS_*.json"""
import json, sys
PLANNED = ["FrenchRoyalty/PPR", "YAGO3-10/RELFIRST", "YAGO3-10/PPR", "DB100K/RELFIRST", "DB100K/PPR"]
READERS = ["Qwen2.5-3B-Instruct", "Llama-3.1-8B-Instruct"]
out, files = sys.argv[1], sys.argv[2:]
R = {}
for f in files:
    r = json.load(open(f)); cell = f"{r['kg']}/{r['retriever']}"
    if cell not in PLANNED: continue
    if r.get("missing_answers", 1) != 0: continue
    R[(r["reader"], cell)] = r
def holm(ps):
    o = sorted(range(len(ps)), key=lambda i: ps[i]); adj = [0.0] * len(ps); run = 0.0
    for k, i in enumerate(o): run = max(run, min(1.0, (len(ps) - k) * ps[i])); adj[i] = run
    return adj
res = {"planned_cells": PLANNED, "family_size": len(PLANNED)}
for reader in READERS:
    res[reader] = {}
    for fam in ("R0", "R1", "R2"):
        items = []
        for cell in PLANNED:
            r = R.get((reader, cell))
            s = r["contrasts"][fam]["hits_hard"] if r and fam in r["contrasts"] else None
            items.append((cell, s))
        adj = holm([s["p_two_sided"] if s else 1.0 for _, s in items])
        rows = []
        for (cell, s), p in zip(items, adj):
            if s is None: rows.append({"cell": cell, "state": "NOT_RUN", "p_holm": round(p, 4)}); continue
            inside = -0.03 <= s["I90"][0] and s["I90"][1] <= 0.03
            state = ("SUPPORTED_WITHIN_INHERITED_MARGIN" if inside else "SUPPORTED") if p < 0.05 else ("WITHIN_INHERITED_MARGIN" if inside else "INCONCLUSIVE")
            rows.append({"cell": cell, "n": s["n"], "mean": s["mean"], "I90": s["I90"], "p": s["p_two_sided"], "p_holm": round(p, 4), "state": state})
        res[reader][fam] = rows
json.dump(res, open(out, "w"), indent=1); print(json.dumps(res, indent=1))
