#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-U-lite (v1.1) : analyse DESCRIPTIVE de l'usage potentiel des entites reponses reintroduites (aucun LLM, aucun test, aucune causalite).
Population R (par graphe) : questions dont l'entite reponse (champ hard masque de prompt_index, condition ...m) figure dans une ligne INFERRED du contexte N1 fige
  et dans aucune ligne du contexte G1 fige (definition A3 v7.1, section 5 : montree et absente de G1). Les effectifs attendus (62, 3, 72) sont compares, sans arret.
Pour chaque lecteur fourni (--reader NOM=DOSSIER_SCORES, fichiers SCORES_<KG>.csv, colonnes qid, arm, vis, sha, hit) :
  tableau croise G1 x N1 (hit) sur R et sur son complement ; Hits@Hard de G1, N1, SA, SP sur R ; verification que le sha du score egale celui du prompt fige.
Denominateurs : Hits@Hard = hits / scores presents (les scores manquants sont comptes a part, jamais comme echecs) ; N1 moins G1 sur le complement
  calcule sur les seules questions ayant les deux scores, avec le nombre de paires publie.
Lecture autorisee : sur R, un hit N1 sans hit G1 est COMPATIBLE avec un usage du candidat reintroduit ; il ne le demontre pas.
Usage : python3 -I eu_lite.py --frozen-dir G6_OUT_v77 --build BUILD --nsrag-pkg PKG --out DIR --reader Qwen2.5-3B=SCORING_v78 --reader Llama-3.1-8B=SCORING_R1
Sorties : EU_LITE_QUESTIONS.csv (une ligne par question de R et par lecteur), EU_LITE_RESULTS.json, EU_LITE_TABLES.md, EU_LITE_FIG.png (si matplotlib).
"""
import argparse, collections, csv, hashlib, json, os, sys
KGS = ("FrenchRoyalty", "YAGO3-10", "DB100K"); EXPECTED_R = {"FrenchRoyalty": 62, "YAGO3-10": 3, "DB100K": 72}
def sha(p):
    h = hashlib.sha256(); f = open(p, "rb")
    for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()
def ctx_lines(prompt):
    i = prompt.rfind("\nCONTEXT:\n")
    if i < 0: raise ValueError("CONTEXT introuvable")
    return [l for l in prompt[i + len("\nCONTEXT:\n"):].split("\n") if l.strip() and l.strip() != "(none)"]
def ents(line):
    p = [x.strip() for x in line.split(" | ")]
    return (p[-3], p[-1]) if len(p) >= 4 else ()
def main():
    ap = argparse.ArgumentParser()
    for k in ("frozen-dir", "build", "nsrag-pkg", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--reader", action="append", required=True)
    a = ap.parse_args(); sys.path.insert(0, a.nsrag_pkg); from nsrag.v24_analysis import norm
    readers = [tuple(x.split("=", 1)) for x in a.reader]; os.makedirs(a.out, exist_ok=True)
    res = {"statut": "descriptif, sans test, sans causalite", "definition_R": "reponse dans une ligne INFERRED de N1 et dans aucune ligne de G1 (prompts figes, vis m)", "par_kg": {}, "entrees_sha256": {}}
    qrows = []
    for kg in KGS:
        fp = os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"); res["entrees_sha256"][f"ic_prompts_{kg}"] = sha(fp)
        pr = {}
        for l in open(fp, encoding="utf-8"):
            if l.strip():
                r = json.loads(l)
                if r.get("vis") == "m" and r.get("arm") in ("G1", "N1", "SA", "SP"):
                    if hashlib.sha256(r["prompt"].encode()).hexdigest()[:16] != r["sha"]: sys.exit(f"prompt altere {kg} {r['qid']}")
                    pr[(r["qid"], r["arm"])] = r
        hard = {}
        for l in open(os.path.join(a.build, f"prompt_index_{kg}.jsonl"), encoding="utf-8"):
            r = json.loads(l)
            if str(r.get("cond"))[-1:] == "m": hard.setdefault(r["qid"], r["hard"])
        qids = sorted({q for q, arm in pr if arm == "N1"})
        R, info = [], {}
        for q in qids:
            h = norm(hard[q]); g1 = pr.get((q, "G1")); n1 = pr[(q, "N1")]
            if g1 is None: continue
            in_g1 = any(h in map(norm, ents(l)) for l in ctx_lines(g1["prompt"]))
            inf_n1 = [l for l in ctx_lines(n1["prompt"]) if l.startswith("INFERRED")]
            shown = any(h in map(norm, ents(l)) for l in inf_n1)
            if shown and not in_g1: R.append(q)
            info[q] = {"dans_G1": in_g1, "montree_N1": shown, "n_inferred_N1": len(inf_n1)}
        d = {"questions": len(qids), "R": len(R), "R_attendu_A3": EXPECTED_R[kg], "R_egal_A3": len(R) == EXPECTED_R[kg],
             "montree_N1": sum(1 for v in info.values() if v["montree_N1"]), "reponse_dans_G1": sum(1 for v in info.values() if v["dans_G1"]), "lecteurs": {}}
        for name, sd in readers:
            scp = os.path.join(sd, f"SCORES_{kg}.csv"); res["entrees_sha256"][f"{name}_SCORES_{kg}"] = sha(scp)
            sc = {(r["qid"], r["arm"]): r for r in csv.DictReader(open(scp, encoding="utf-8")) if r.get("vis") == "m"}
            sha_bad = [k for k in sc if k in pr and sc[k].get("sha") not in (None, "", pr[k]["sha"])]
            H = lambda q, arm: int(sc[(q, arm)]["hit"]) if (q, arm) in sc else None
            def cross(qs):
                c = collections.Counter((H(q, "G1"), H(q, "N1")) for q in qs)
                return {"n": len(qs), "G1_0_N1_0": c[(0, 0)], "G1_0_N1_1": c[(0, 1)], "G1_1_N1_0": c[(1, 0)], "G1_1_N1_1": c[(1, 1)], "manquants": sum(v for k, v in c.items() if None in k)}
            rest = [q for q in qids if q not in set(R) and (q, "G1") in pr]
            def hits_of(arm):
                valid = [v for v in (H(q, arm) for q in R) if v is not None]
                return sum(1 for v in valid if v == 1), len(valid), len(R) - len(valid)
            hits = {arm: hits_of(arm) for arm in ("G1", "N1", "SA", "SP")}
            paired = [q for q in rest if H(q, "N1") is not None and H(q, "G1") is not None]
            d["lecteurs"][name] = {"sha_score_different_du_prompt": len(sha_bad), "R_G1xN1": cross(R), "complement_G1xN1": cross(rest),
                                   "R_hits_par_bras": {arm: {"hits": h_, "n": n_, "manquants": m_, "Hits@Hard": (round(h_ / n_, 4) if n_ else None)} for arm, (h_, n_, m_) in hits.items()},
                                   "complement_n": len(rest), "complement_paires_valides": len(paired),
                                   "complement_hits_N1_moins_G1": (round(sum(H(q, "N1") - H(q, "G1") for q in paired) / len(paired), 4) if paired else None)}
            for q in R:
                qrows.append({"kg": kg, "lecteur": name, "qid": q, "hard": hard[q], "n_inferred_N1": info[q]["n_inferred_N1"], "G1": H(q, "G1"), "N1": H(q, "N1"), "SA": H(q, "SA"), "SP": H(q, "SP")})
        res["par_kg"][kg] = d
    with open(os.path.join(a.out, "EU_LITE_QUESTIONS.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=["kg", "lecteur", "qid", "hard", "n_inferred_N1", "G1", "N1", "SA", "SP"]); w.writeheader(); [w.writerow(r) for r in qrows]
    json.dump(res, open(os.path.join(a.out, "EU_LITE_RESULTS.json"), "w"), indent=1, ensure_ascii=False)
    L = ["| Graphe | Lecteur | R | G1 0, N1 1 | G1 1, N1 0 | G1 1, N1 1 | G1 0, N1 0 | Manquants | Hits@Hard G1 | Hits@Hard N1 | Complément : N1 moins G1 (paires) |", "|---|---|---:|---:|---:|---:|---:|---:|---:|---:|---|"]
    for kg, d in res["par_kg"].items():
        for name, x in d["lecteurs"].items():
            c = x["R_G1xN1"]; hb = x["R_hits_par_bras"]
            L.append(f"| {kg} | {name} | {d['R']} | {c['G1_0_N1_1']} | {c['G1_1_N1_0']} | {c['G1_1_N1_1']} | {c['G1_0_N1_0']} | {c['manquants']} | {hb['G1']['Hits@Hard']} | {hb['N1']['Hits@Hard']} | {x['complement_hits_N1_moins_G1']} ({x['complement_paires_valides']} sur {x['complement_n']}) |")
    open(os.path.join(a.out, "EU_LITE_TABLES.md"), "w", encoding="utf-8").write("\n".join(L) + "\n")
    try:
        import matplotlib; matplotlib.use("Agg"); import matplotlib.pyplot as plt
        labs, g1, n1 = [], [], []
        for kg, d in res["par_kg"].items():
            for name, x in d["lecteurs"].items():
                if d["R"] >= 10: labs.append(f"{kg}\n{name}\n(R = {d['R']})"); g1.append(x["R_hits_par_bras"]["G1"]["Hits@Hard"]); n1.append(x["R_hits_par_bras"]["N1"]["Hits@Hard"])
        if labs:
            fig, ax = plt.subplots(figsize=(1.9 * len(labs) + 2, 3.6)); xs = range(len(labs))
            ax.bar([i - 0.18 for i in xs], g1, 0.36, label="G1", color="#9aa5b1"); ax.bar([i + 0.18 for i in xs], n1, 0.36, label="N1", color="#2b6cb0")
            ax.set_xticks(list(xs)); ax.set_xticklabels(labs, fontsize=8); ax.set_ylabel("Hits@Hard sur R"); ax.set_ylim(0, 1); ax.legend(frameon=False)
            ax.set_title("E-U-lite : questions à entité réponse réintroduite (descriptif)", fontsize=9); fig.tight_layout(); fig.savefig(os.path.join(a.out, "EU_LITE_FIG.png"), dpi=200)
    except ImportError:
        pass
    print(json.dumps({kg: {k: v for k, v in d.items() if k != "lecteurs"} | {"lecteurs": {n: x["R_G1xN1"] | {"hits": x["R_hits_par_bras"]} for n, x in d["lecteurs"].items()}} for kg, d in res["par_kg"].items()}, indent=1, ensure_ascii=False))
if __name__ == "__main__":
    main()
