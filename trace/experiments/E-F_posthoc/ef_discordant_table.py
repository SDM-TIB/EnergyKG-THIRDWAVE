#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-F, analyse descriptive a posteriori (AUCUN LLM, aucun graphe) : pour les questions de S* dont le score change entre N1 et SF
(contraste A), quelles lignes INFERRED SF a-t-il retirees, et l'entite reponse (champ 'hard' masque) y figurait-elle ?
Analyse NON preenregistree, descriptive, sans causalite ; elle ne modifie aucun resultat de E-F.
Lignes retirees = lignes du CONTEXT du prompt N1 fige absentes du prompt SF (difference de multiensembles, ordre de N1).
Usage : python3 -I ef_discordant_table.py --kg FrenchRoyalty --frozen-dir G6_OUT_v77 --ef-dir EF_AUDIT_v121/FrenchRoyalty
        --build BUILD_DIR --scores-all EF_SCORES_ALL.csv --campaign-dir CAMPAIGN_OUT_v78 --ef-answers EF_RUN --nsrag-pkg PKG --out DIR
Sorties : EF_DISCORDANT_A_<KG>.csv, EF_DISCORDANT_A_<KG>.md, EF_DISCORDANT_A_<KG>.json
"""
import argparse, collections, csv, hashlib, json, os, sys

def ctx_lines(prompt):
    i = prompt.rfind("\nCONTEXT:\n")
    if i < 0: raise ValueError("CONTEXT introuvable")
    return [l for l in prompt[i + len("\nCONTEXT:\n"):].split("\n") if l.strip() and l.strip() != "(none)"]

def triple(line):
    p = [x.strip() for x in line.split(" | ")]
    if len(p) < 4: return (p[0], "", "", "")
    return (p[0], p[-3], p[-2], p[-1])

def main():
    ap = argparse.ArgumentParser()
    for k in ("kg", "frozen-dir", "ef-dir", "build", "scores-all", "campaign-dir", "ef-answers", "nsrag-pkg", "out"): ap.add_argument("--" + k, required=True)
    a = ap.parse_args(); kg = a.kg
    sys.path.insert(0, a.nsrag_pkg); from nsrag.v24_analysis import norm
    n1 = {}
    for l in open(os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"), encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            if r["vis"] == "m" and r["arm"] == "N1":
                if hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] != r["sha"]: sys.exit("prompt N1 altere : %s" % r["qid"])
                n1[r["qid"]] = r
    sf = {}
    for l in open(os.path.join(a.ef_dir, f"ef_prompts_{kg}.jsonl"), encoding="utf-8"):
        if l.strip():
            r = json.loads(l)
            if r["arm"] == "SF": sf[r["qid"]] = r
    strat = set(json.load(open(os.path.join(a.ef_dir, f"ef_stratum_qids_{kg}.json"))))
    nop = set(json.load(open(os.path.join(a.ef_dir, f"EF_PROMPT_AUDIT_{kg}.json")))["questions_without_placebo"])
    star = sorted(strat - nop)
    hard = {}
    for l in open(os.path.join(a.build, f"prompt_index_{kg}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if str(r["cond"])[-1:] == "m": hard.setdefault(r["qid"], r["hard"])
    sc = collections.defaultdict(dict)
    for r in csv.DictReader(open(a.scores_all, encoding="utf-8")):
        if r["kg"] == kg: sc[r["qid"]][r["arm"]] = int(float(r["score"]))
    resp = {}
    for p in (os.path.join(a.campaign_dir, f"campaign_answers_{kg}.jsonl"), os.path.join(a.ef_answers, f"ef_answers_{kg}.jsonl")):
        if os.path.exists(p):
            for l in open(p, encoding="utf-8"):
                if l.strip():
                    r = json.loads(l); resp[r["sha"]] = r.get("response")
    rows, per_q = [], {}
    for q in star:
        h = norm(hard[q]); L1 = ctx_lines(n1[q]["prompt"]); L2 = ctx_lines(sf[q]["prompt"])
        left = collections.Counter(L2); removed = []
        for l in L1:
            if left[l] > 0: left[l] -= 1
            else: removed.append(l)
        if sum(left.values()) != 0: sys.exit("SF n'est pas une sous-suite de N1 : %s" % q)
        if len(removed) != int(sf[q].get("k_removed", len(removed))): sys.exit("k_removed different : %s" % q)
        has = lambda line: h in (norm(triple(line)[1]), norm(triple(line)[3]))
        in_removed = any(has(l) for l in removed)
        in_sf_inferred = any(has(l) for l in L2 if l.startswith("INFERRED"))
        in_declared = any(has(l) for l in L2 if l.startswith("DECLARED"))
        v = sc[q]["SF"] - sc[q]["N1"]; var = "gain" if v > 0 else "perte" if v < 0 else "inchange"
        per_q[q] = {"N1": sc[q]["N1"], "SF": sc[q]["SF"], "variation": var, "n_retirees": len(removed), "reponse_dans_retire": in_removed,
                    "reponse_dans_autre_infere_SF": in_sf_inferred, "reponse_dans_declare": in_declared}
        if v != 0:
            for l in removed:
                k, s, rel, o = triple(l)
                rows.append({"qid": q, "N1": sc[q]["N1"], "SF": sc[q]["SF"], "variation": var, "ligne_retiree": l, "sujet": s, "relation": rel, "objet": o,
                             "entite_reponse_masquee": hard[q], "reponse_dans_ce_candidat": has(l), "reponse_dans_un_candidat_retire": in_removed,
                             "reponse_dans_autre_infere_SF": in_sf_inferred, "reponse_dans_declare": in_declared,
                             "reponse_N1": (resp.get(n1[q]["sha"]) or "")[:200], "reponse_SF": (resp.get(sf[q]["sha"]) or "")[:200]})
    cross = collections.Counter((d["variation"] if d["variation"] != "inchange" else ("inchange_hit" if d["N1"] else "inchange_echec"), d["reponse_dans_retire"]) for d in per_q.values())
    summ = {"kg": kg, "n_S_star": len(star), "discordantes_A": sum(1 for d in per_q.values() if d["variation"] != "inchange"),
            "gains": sum(1 for d in per_q.values() if d["variation"] == "gain"), "pertes": sum(1 for d in per_q.values() if d["variation"] == "perte"),
            "S_star_avec_reponse_dans_un_candidat_retire": sum(1 for d in per_q.values() if d["reponse_dans_retire"]),
            "croisement_variation_x_reponse_dans_retire": {f"{k[0]}|{k[1]}": v for k, v in sorted(cross.items())},
            "relations_retirees_discordantes": dict(collections.Counter(r["relation"] for r in rows)),
            "statut": "descriptif, a posteriori, non preenregistre, sans causalite", "par_question_discordante": {q: d for q, d in per_q.items() if d["variation"] != "inchange"}}
    os.makedirs(a.out, exist_ok=True)
    cols = ["qid", "N1", "SF", "variation", "ligne_retiree", "sujet", "relation", "objet", "entite_reponse_masquee", "reponse_dans_ce_candidat", "reponse_dans_un_candidat_retire",
            "reponse_dans_autre_infere_SF", "reponse_dans_declare", "reponse_N1", "reponse_SF"]
    with open(os.path.join(a.out, f"EF_DISCORDANT_A_{kg}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); [w.writerow(r) for r in rows]
    with open(os.path.join(a.out, f"EF_DISCORDANT_A_{kg}.md"), "w", encoding="utf-8") as f:
        f.write("| QID | N1 | SF | Variation | Candidat retire | Relation | Entite reponse dans ce candidat | Entite reponse dans un autre infere de SF | Dans un fait declare |\n|---|---:|---:|---|---|---|---|---|---|\n")
        for r in rows:
            f.write("| %s | %d | %d | %s | %s, %s, %s | %s | %s | %s | %s |\n" % (r["qid"], r["N1"], r["SF"], r["variation"], r["sujet"], r["relation"], r["objet"], r["relation"],
                    "oui" if r["reponse_dans_ce_candidat"] else "non", "oui" if r["reponse_dans_autre_infere_SF"] else "non", "oui" if r["reponse_dans_declare"] else "non"))
    json.dump(summ, open(os.path.join(a.out, f"EF_DISCORDANT_A_{kg}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps({k: v for k, v in summ.items() if k != "par_question_discordante"}, indent=1, ensure_ascii=False))

if __name__ == "__main__":
    main()
