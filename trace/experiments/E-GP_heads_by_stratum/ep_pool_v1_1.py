#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-GP v1.1 (aucun LLM, descriptif) : ou la regle s'arrete-t-elle ? Groundings, tete candidate, preuve.
v1.1 : en plus, pour chaque tete retiree par construction (faits retires du lot, exclus par la campagne avant toute preuve),
tentative de preuve DIAGNOSTIQUE sur G1 avec prove_goal (memes regles, meme profondeur, meme max_proofs que l'appel) ;
la campagne n'est pas modifiee : la tete reste exclue des candidats. Champ : removed_answer_head_provable_G1.

Rejoue le constructeur de contextes v24 (memes questions, faits retires, regles, groundings, parametres ; build_kg, on_batch) en
enveloppant ns_retrieve_like : la campagne recoit exactement les memes candidats (les max_facts premiers d'un meme classement).
Pour chaque question, a partir des groundings dont la tete a pour sujet l'entite sujet :
  tetes generees (avant tout filtre) -> retirees par construction (fait retire du lot) ou deja dans G -> eligibles
  -> essayees (prove_budget, RND) -> prouvees sur G (liste complete, sans plafond) -> rang.
Categorie de l'entite reponse, exclusive, par priorite :
  ANSWER_HEAD_PROVEN > ANSWER_HEAD_GENERATED_NOT_PROVEN > NOT_TESTED_BUDGET > ANSWER_ONLY_IN_REMOVED_HEADS
  > ANSWER_HEAD_ALREADY_IN_G > ANSWER_HEAD_NOT_GENERATED (dont NO_GROUNDING : aucun grounding pour le sujet).
Portes : nsrag.v24 importe depuis --pkg ; liste prouvee coherente (prouvees incluses dans essayees) ; si --rq2 : pour chaque qid,
nombre de candidats prouves = n_produced_ext et rang de la reponse = answer_rank_in_produced_ext (rejeu RQ2v2, plafond 32 jamais atteint).
Ne modifie ni prompts, ni reponses, ni scores, ni contrastes.
Usage : python3 -I ep_pool.py --pkg nsrag_v22 --kg KG --nt G.nt --rules E8.csv --artifacts ART --out OUT [--sets ORIG,EXT] [--rq2 CSV] [--ed CSV]
"""
import argparse, csv, hashlib, inspect, json, os, sys, time
from collections import Counter

CAP_RND_DEFAULT = {"FrenchRoyalty": 300, "YAGO3-10": 300, "DB100K": 100}   # comme rq2_recompute v1 et v2
ORDER = ["ANSWER_HEAD_PROVEN", "ANSWER_HEAD_GENERATED_NOT_PROVEN", "NOT_TESTED_BUDGET", "ANSWER_ONLY_IN_REMOVED_HEADS",
         "ANSWER_HEAD_ALREADY_IN_G", "ANSWER_HEAD_NOT_GENERATED"]


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def classify(answer, rec):
    """rec : heads_all (ordre), in_g, removed, attempted, proved (liste ordonnee). Retourne (categorie, details)."""
    carry = [h for h in rec["heads_all"] if answer in (h[0], h[2])]
    proved_rank = next((i + 1 for i, h in enumerate(rec["proved"]) if answer in (h[0], h[2])), None)
    d = {"n_heads_with_answer": len(carry), "answer_rank_proved": proved_rank or ""}
    if proved_rank is not None: return "ANSWER_HEAD_PROVEN", d
    if not carry:
        d["no_grounding"] = int(rec["n_rows"] == 0); return "ANSWER_HEAD_NOT_GENERATED", d
    if any(h in rec["attempted"] for h in carry): return "ANSWER_HEAD_GENERATED_NOT_PROVEN", d
    if any(h in rec["eligible"] for h in carry): return "NOT_TESTED_BUDGET", d
    if any(h in rec["removed"] for h in carry):
        rp = rec.get("rem_prov", {})
        if rp: d["removed_answer_head_provable_G1"] = int(any(rp.get(h, False) for h in carry if h in rec["removed"]))
        return "ANSWER_ONLY_IN_REMOVED_HEADS", d
    return "ANSWER_HEAD_ALREADY_IN_G", d


def make_wrapper(orig, local_name, canonical_fact, buf, prove_goal=None, depth=3):
    sig = inspect.signature(orig)

    def wrapped(*args, **kw):
        b = sig.bind(*args, **kw); b.apply_defaults(); A = dict(b.arguments)
        entity = local_name(A["topic"]); kg = A["kg_facts"]
        removed = {canonical_fact(h) for h in (A["exclude_heads"] or [])}
        tr = local_name(A["target_relation"]) if A["target_relation"] is not None else None
        heads_all, first, rows, rules = [], {}, 0, set()
        for gr in A["groundings"]:
            h = canonical_fact(gr["head"])
            if h[0] != entity: continue
            rows += 1; rules.add(gr["rule_id"])
            if h not in heads_all and h not in first: heads_all.append(h)
            if h in first or h in kg or h in removed: continue
            first[h] = gr
        eligible = list(first)
        attempted = list(eligible)
        pb = A["prove_budget"]
        if pb is not None and len(attempted) > pb:
            attempted.sort(key=lambda h: (0 if (tr is not None and local_name(h[1]) == tr) else 1, -first[h]["pca_confidence"], first[h]["rule_id"], repr(h)))
            attempted = attempted[:pb]
        base = A["max_facts"]
        A2 = dict(A); A2["max_facts"] = 10 ** 9
        full = orig(**A2)
        proved = [tuple(c["head"]) for c in full]
        rem_prov = {}
        if prove_goal is not None:
            for h in heads_all:
                if h in removed:
                    rem_prov[h] = bool(prove_goal(h, A["idx"], A["rules_by_rel"], depth, A["max_proofs"]))
        buf.append({"rem_prov": rem_prov, "heads_all": heads_all, "in_g": {h for h in heads_all if h in kg}, "removed": {h for h in heads_all if h in removed},
                    "eligible": set(eligible), "attempted": set(attempted), "proved": proved, "n_rows": rows, "n_rules": len(rules)})
        return full[:base]
    return wrapped


def main():
    ap = argparse.ArgumentParser()
    for k in ("pkg", "kg", "nt", "rules", "artifacts", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--sets", default="ORIG,EXT"); ap.add_argument("--cap-rnd", type=int, default=None)
    ap.add_argument("--n-ext", type=int, default=1000); ap.add_argument("--n-rnd", type=int, default=1000); ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--rq2", default=None); ap.add_argument("--ed", default=None)
    a = ap.parse_args(); pkg = os.path.abspath(a.pkg); os.makedirs(a.out, exist_ok=True)
    sets = tuple(x for x in a.sets.split(",") if x); cap_rnd = a.cap_rnd if a.cap_rnd is not None else CAP_RND_DEFAULT[a.kg]
    sys.path.insert(0, pkg)
    from nsrag import v24 as V
    from nsrag.kg import local_name
    from nsrag.evidence import canonical_fact, prove_goal, MAX_PROOF_DEPTH
    if not os.path.abspath(V.__file__).startswith(pkg): sys.exit("ERREUR : nsrag.v24 importe hors de --pkg")
    buf, rows_out, bad = [], [], []
    V.ns_retrieve_like = make_wrapper(V.ns_retrieve_like, local_name, canonical_fact, buf, prove_goal, MAX_PROOF_DEPTH)
    t0 = time.time()

    def hook(origin, batch, rows, removed, recs):
        calls = list(buf); buf.clear()
        if len(calls) != len(rows): sys.exit(f"ERREUR : {len(calls)} appels pour {len(rows)} questions ({origin} {batch})")
        for q, rec in zip(rows, calls):
            ans = local_name(q["hard_answer"]); cat, d = classify(ans, rec)
            if not set(rec["proved"]) <= rec["attempted"]: bad.append(q["question_id"])
            rows_out.append({"kg": a.kg, "qid": q["question_id"], "set": origin, "batch": batch, "relation": q["relation"],
                             "n_grounding_rows": rec["n_rows"], "n_rules": rec["n_rules"], "n_heads": len(rec["heads_all"]),
                             "n_heads_removed": len(rec["removed"]), "n_heads_in_G": len(rec["in_g"]), "n_eligible": len(rec["eligible"]),
                             "n_attempted": len(rec["attempted"]), "n_proved": len(rec["proved"]), "category": cat, **d})
        print(f"lot {origin} {batch} : {len(rows)} questions ({time.time() - t0:.0f} s)", flush=True)

    V.build_kg(a.kg, a.nt, a.rules, a.artifacts, n_ext=a.n_ext, n_rnd=a.n_rnd, cap_rnd=cap_rnd, seed=a.seed, log=print, only=set(sets), on_batch=hook)
    if not rows_out: sys.exit("ERREUR : aucune ligne")
    gate = {"questions": len(rows_out), "prouvees_hors_essayees": len(bad)}
    ok = not bad
    if a.rq2:
        R = {r["qid"]: r for r in csv.DictReader(open(a.rq2, encoding="utf-8"))}
        mism = [r["qid"] for r in rows_out if r["qid"] not in R or int(R[r["qid"]]["n_produced_ext"] or 0) != min(r["n_proved"], 32)
                or str(R[r["qid"]]["answer_rank_in_produced_ext"]).strip() != str(r["answer_rank_proved"])]
        gate.update({"rq2_ecarts": len(mism), "rq2_exemples": mism[:5]}); ok = ok and not mism
    res = {"toutes": {"questions": len(rows_out), "categories": dict(Counter(r["category"] for r in rows_out)),
                      "removed_head_provable_G1": sum(int(r.get("removed_answer_head_provable_G1") or 0) for r in rows_out), "no_grounding": sum(int(r.get("no_grounding") or 0) for r in rows_out)}}
    if a.ed:
        D = {r["qid"]: r for r in csv.DictReader(open(a.ed, encoding="utf-8"))}
        for pop, cond in (("perdue_incompletude", lambda q: D[q]["dispo_G1"] == "0"), ("coupee_budget", lambda q: D[q]["dispo_G1"] == "1" and D[q]["expo_G1"] == "0")):
            rs = [r for r in rows_out if r["qid"] in D and cond(r["qid"])]
            res[pop] = {"questions": len(rs), "categories": dict(Counter(r["category"] for r in rs)), "no_grounding": sum(int(r.get("no_grounding") or 0) for r in rs),
                        "removed_head_provable_G1": sum(int(r.get("removed_answer_head_provable_G1") or 0) for r in rs),
                        "par_lot": {s: dict(Counter(r["category"] for r in rs if r["set"] == s)) for s in sets}}
    rep = {"kg": a.kg, "statut": "descriptif, sans LLM ; porte " + ("PASSEE" if ok else "ECHOUEE"), "sets": sets, "cap_rnd": cap_rnd, "portes": gate, "categories_ordre": ORDER,
           "resultats": res, "entrees_sha256": {"graphe": sha(a.nt), "regles": sha(a.rules), "groundings": sha(os.path.join(a.artifacts, "groundings_E2.json")),
           "test_questions": sha(os.path.join(a.artifacts, "test_questions.json")), "rq2": sha(a.rq2) if a.rq2 else None, "ed": sha(a.ed) if a.ed else None,
           "ep_pool_v1_1.py": sha(__file__), "v24.py": sha(V.__file__)}, "secondes": round(time.time() - t0, 1)}
    json.dump(rep, open(os.path.join(a.out, f"EGP_{a.kg}.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    cols = sorted({k for r in rows_out for k in r}, key=lambda k: list(rows_out[0]).index(k) if k in rows_out[0] else 99)
    with open(os.path.join(a.out, f"EGP_QUESTIONS_{a.kg}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols); w.writeheader(); w.writerows(rows_out)
    print(json.dumps(rep, indent=1, ensure_ascii=False)); sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
