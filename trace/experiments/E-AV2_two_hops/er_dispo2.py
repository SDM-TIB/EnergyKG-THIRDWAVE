#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-AV2 (aucun LLM, descriptif complementaire) : disponibilite a un saut (A1, mesure E-AV) et a deux sauts (A2), AVANT tout budget.
A2 : l'entite reponse est a distance au plus 2 de l'entite sujet dans G1 (graphe du lot, faits retires exclus), aretes NON orientees
(relation inverse incluse), faits type et litteraux exclus (semantic_facts_v20_order), chemins par un fait retire impossibles (G1),
entites dedupliquees : A2 = A1 ou (N1(sujet) inter N1(reponse)) prive de {sujet, reponse} non vide. Pas de recherche de chemins plus longs.

Pour chaque question de la campagne figee (memes questions, memes faits retires que E-R-lite et la campagne v24) :
  dispo_G0 / dispo_G1 : l'entite reponse figure dans AU MOINS UN fait incident a l'entite sujet (voisinage a un saut complet, sans plafond),
                        sur G0 (graphe complet) / G1 (graphe du lot, faits retires exclus) ;
  expo_G0 / expo_G1   : l'entite reponse figure dans les 8 faits ONEHOP (retriever de la campagne), c.-a-d. l'exposition declaree ;
  n_inc_G0 / n_inc_G1 : taille du voisinage a un saut.
Entonnoir declare : disponible -> expose ; perte par budget = disponible et non expose.
Porte bloquante (code 2) : ONEHOP sur G1 reproduit les lignes DECLARED du prompt G1 fige pour chaque question, et expo_G1 / expo_G0 = 518/907, 204/406, 608/1 414.
Ne modifie ni prompts, ni reponses, ni scores ; ne touche pas aux contrastes C1 a C4.

Usage : python3 -I er_dispo.py --name KG --kg-nt GRAPH.nt --frozen-dir G6_OUT_v77 --build BUILD --nsrag-pkg nsrag_v22 --out OUT [--test-questions test_questions.json]
Sorties : EAV2_<KG>.json, EAV2_QUESTIONS_<KG>.csv. Porte supplementaire : A1 = 1 implique A2 = 1 (controle de coherence).
"""
import argparse, csv, hashlib, json, os, re, sys, time
from collections import defaultdict, Counter

EXPECT_G1 = {"FrenchRoyalty": 518, "YAGO3-10": 204, "DB100K": 608}
EXPECT_G0 = {"FrenchRoyalty": 907, "YAGO3-10": 406, "DB100K": 1414}
CTX = "\n\nCONTEXT:\n"
TOK = re.compile(r"\bE[A-Z2-7]{6,}\b")


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def body(prompt):
    b = prompt.rpartition(CTX)[2]
    return [] if b == "(none)" else b.split("\n")


def main():
    ap = argparse.ArgumentParser()
    for k in ("name", "kg-nt", "frozen-dir", "build", "nsrag-pkg", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--test-questions", default=None)
    a = ap.parse_args(); name = a.name
    sys.path.insert(0, a.nsrag_pkg)
    from nsrag.evidence import semantic_facts_v20_order, canonical_fact
    from nsrag.controls import EntityMasker
    from nsrag.v24 import incident_index, onehop
    t0 = time.time(); os.makedirs(a.out, exist_ok=True)
    F = semantic_facts_v20_order(a.kg_nt); out_idx, in_idx = incident_index(F)
    masker = EntityMasker.from_graph(F, extra=[], salt=f"nsrag-v24|{name}"); fwd, rev = masker._fwd, masker._rev
    mk = lambda e: fwd.get(e, e); um = lambda t: rev.get(t, t)
    P = {}
    for l in open(os.path.join(a.frozen_dir, f"ic_prompts_{name}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r["vis"] == "m" and r["arm"] == "G1": P[r["qid"]] = r["prompt"]
    idx = {}
    for l in open(os.path.join(a.build, f"prompt_index_{name}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if str(r["cond"]).endswith("m"): idx.setdefault(r["qid"], r)
    qids = sorted(q for q in idx if q in P)
    rows = {}
    for q in qids:
        r = idx[q]; qline = P[q].split("QUESTION:\n", 1)[1].split("\n", 1)[0]
        toks = [t for t in TOK.findall(qline) if t in rev]
        rows[q] = {"set": r["set"], "batch": str(r["batch"]), "relation": r["relation"], "hard": um(r["hard"]), "topic": um(toks[0]) if toks else None}
    removed = defaultdict(set)
    for q, r in rows.items():
        if r["set"] != "ORIG": removed[(r["set"], r["batch"])].add((r["topic"], r["relation"], r["hard"]))
    orig_exact = bool(a.test_questions)
    if orig_exact:
        removed[("ORIG", "0")] = {canonical_fact(x["head"]) for x in json.load(open(a.test_questions, encoding="utf-8"))}
    else:
        removed[("ORIG", "0")] = {(r["topic"], r["relation"], r["hard"]) for r in rows.values() if r["set"] == "ORIG"}

    def incident(topic, excl):
        fs = set()
        for r_, objs in out_idx.get(topic, {}).items(): fs |= {(topic, r_, o) for o in objs}
        for r_, subs in in_idx.get(topic, {}).items(): fs |= {(s, r_, topic) for s in subs}
        return fs - excl

    def nbrs(e, excl):
        return {o for f in incident(e, excl) for o in (f[0], f[2]) if o != e}

    out, bad = [], []
    for q in qids:
        r = rows[q]; rem = removed[(r["set"], r["batch"])]; topic, hard = r["topic"], r["hard"]
        inc0, inc1 = incident(topic, set()), incident(topic, rem)
        oh0, oh1 = onehop(topic, out_idx, in_idx, set()), onehop(topic, out_idx, in_idx, rem)
        frozen = [l for l in body(P[q]) if l.startswith("DECLARED")]
        if ["DECLARED | %s | %s | %s" % (mk(s), p, mk(o)) for s, p, o in oh1] != frozen: bad.append(q)
        has = lambda fs: int(any(hard in (f[0], f[2]) for f in fs))
        a1 = has(inc1)
        n1t = nbrs(topic, rem); n1a = nbrs(hard, rem) if hard else set()
        mid = (n1t & n1a) - {topic, hard}
        a2 = int(a1 or bool(mid))
        out.append({"kg": name, "qid": q, "set": r["set"], "batch": r["batch"], "relation": r["relation"],
                    "n_inc_G0": len(inc0), "n_inc_G1": len(inc1), "dispo_G0": has(inc0), "dispo_G1": a1, "A2_G1": a2, "n_intermediaires": len(mid), "n_voisins_sujet_G1": len(n1t), "expo_G0": has(oh0), "expo_G1": has(oh1)})
    n = len(out); S = lambda k: sum(x[k] for x in out)
    syn = {k: S(k) for k in ("dispo_G0", "dispo_G1", "expo_G0", "expo_G1")}
    syn.update({k + "_pct": round(100 * syn[k] / n, 1) for k in list(syn)})
    syn["perte_budget_G0"] = sum(x["dispo_G0"] and not x["expo_G0"] for x in out)
    syn["perte_budget_G1"] = sum(x["dispo_G1"] and not x["expo_G1"] for x in out)
    syn["perte_incompletude_dispo"] = sum(x["dispo_G0"] and not x["dispo_G1"] for x in out)
    syn["entonnoir_G1"] = dict(Counter(f"dispo{x['dispo_G1']}_expo{x['expo_G1']}" for x in out))
    syn["entonnoir_G0"] = dict(Counter(f"dispo{x['dispo_G0']}_expo{x['expo_G0']}" for x in out))
    med = lambda k: sorted(x[k] for x in out)[n // 2]
    syn["voisinage_median_G0"], syn["voisinage_median_G1"] = med("n_inc_G0"), med("n_inc_G1")
    syn["A2_G1"] = S("A2_G1"); syn["A2_G1_pct"] = round(100 * syn["A2_G1"] / n, 1)
    syn["etats_A1_A2"] = dict(Counter(f"A1={x['dispo_G1']}_A2={x['A2_G1']}" for x in out))
    lost = [x for x in out if x["dispo_G1"] == 0]
    syn["perdues_incompletude"] = len(lost); syn["perdues_atteignables_a_2_sauts"] = sum(x["A2_G1"] for x in lost)
    gate = {"questions": n, "onehop_G1_non_reproduits": len(bad), "exemples": bad[:5], "ORIG_faits_retires_exacts": orig_exact,
            "expo_G1": syn["expo_G1"], "expo_G1_attendu": EXPECT_G1.get(name), "expo_G0": syn["expo_G0"], "expo_G0_attendu": EXPECT_G0.get(name)}
    incoh = sum(1 for x in out if x["dispo_G1"] == 1 and x["A2_G1"] == 0); gate["A1_sans_A2"] = incoh
    ok = not bad and not incoh and syn["expo_G1"] == EXPECT_G1.get(name) and syn["expo_G0"] == EXPECT_G0.get(name)
    rep = {"kg": name, "statut": "E-AV2, descriptif complementaire, sans LLM ; porte " + ("PASSEE" if ok else "ECHOUEE"), "portes": gate, "synthese": syn,
           "entrees_sha256": {"graphe": sha(a.kg_nt), "ic_prompts": sha(os.path.join(a.frozen_dir, f"ic_prompts_{name}.jsonl")),
                              "prompt_index": sha(os.path.join(a.build, f"prompt_index_{name}.jsonl")),
                              "test_questions": sha(a.test_questions) if a.test_questions else None, "er_dispo2.py": sha(__file__)},
           "secondes": round(time.time() - t0, 1)}
    json.dump(rep, open(os.path.join(a.out, f"EAV2_{name}.json"), "w", encoding="utf-8"), indent=1, ensure_ascii=False)
    with open(os.path.join(a.out, f"EAV2_QUESTIONS_{name}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(out[0])); w.writeheader(); w.writerows(out)
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
