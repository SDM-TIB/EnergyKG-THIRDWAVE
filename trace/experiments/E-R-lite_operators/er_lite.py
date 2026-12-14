#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-R-lite (aucun LLM) : la presence de la reponse dans le contexte depend-elle du retriever ?

Retrievers compares, meme budget de 8 faits declares, memes questions, memes faits retires, memes candidats INFERRED que la campagne :
  ONEHOP  : retriever de la campagne (v24.onehop) : faits incidents a l'entite sujet, tries par (relation, sujet, objet), 8 premiers ; la question n'est pas utilisee.
  RELFIRST: memes faits incidents, la relation de la question d'abord, puis le meme tri ; variante minimale sensible a la question.
  PPR     : Personalized PageRank sur le graphe non oriente (graphe du lot), graine = entite sujet, amortissement 0,5 (comme HippoRAG), 50 iterations ;
            faits classes par la somme des scores PPR de leurs deux extremites (operateur Aggregator de DIGIMON), 8 premiers, egalites departagees par (relation, sujet, objet).
Graphes : G0 = graphe complet (aucun fait retire) ; G1 = graphe du lot (faits retires du lot exclus), definition de la campagne v24.
Candidats montres : lignes INFERRED du prompt N1 fige (masque), dans leur ordre ; avec un contexte de k faits declares, les 12 - k premiers sont montres (fixed_context).

Porte bloquante (code 2) : pour CHAQUE question, ONEHOP sur G1, masque, doit reproduire exactement les lignes DECLARED du prompt G1 fige ;
les taux ONEHOP doivent reproduire les valeurs publiees (reponse dans G1, dans G0 ; reintroduction 62 / 3 / 72).
Faits retires : EXT et RND = tetes des questions du meme lot (prompt_index) ; ORIG = toutes les tetes de test_questions.json (--test-questions), comme la campagne ;
sans ce fichier, ORIG est approche par les 100 tetes ORIG et la porte le signale.

Usage : python3 -I er_lite.py --name KG --kg-nt GRAPH.nt --frozen-dir G6_OUT_v77 --build BUILD_DIR --nsrag-pkg nsrag_v22 --out OUT [--test-questions test_questions.json]
Sorties : ER_LITE_<KG>.json (synthese, portes), ER_LITE_QUESTIONS_<KG>.csv, ER_CONTEXTS_<KG>.jsonl (lignes DECLARED masquees par retriever, pour G0 et G1).
"""
import argparse, csv, hashlib, json, os, re, sys, time
from collections import defaultdict

EXPECT_R = {"FrenchRoyalty": 62, "YAGO3-10": 3, "DB100K": 72}
EXPECT_G1 = {"FrenchRoyalty": 518, "YAGO3-10": 204, "DB100K": 608}
EXPECT_G0 = {"FrenchRoyalty": 907, "YAGO3-10": 406, "DB100K": 1414}
CTX = "\n\nCONTEXT:\n"
TOK = re.compile(r"\bE[A-Z2-7]{6,}\b")
DAMP, ITERS, K = 0.5, 50, 8


def sha(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""): h.update(b)
    return h.hexdigest()


def body(prompt):
    b = prompt.rpartition(CTX)[2]
    return [] if b == "(none)" else b.split("\n")


def fields(line):
    parts = [x.strip() for x in line.split(" | ")]
    return parts[-3], parts[-2], parts[-1]


def main():
    ap = argparse.ArgumentParser()
    for k in ("name", "kg-nt", "frozen-dir", "build", "nsrag-pkg", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--test-questions", default=None)
    a = ap.parse_args(); name = a.name
    sys.path.insert(0, a.nsrag_pkg)
    import numpy as np
    from scipy import sparse
    from nsrag.evidence import semantic_facts_v20_order, canonical_fact
    from nsrag.controls import EntityMasker
    from nsrag.v24 import incident_index, onehop
    t0 = time.time(); os.makedirs(a.out, exist_ok=True)
    F = semantic_facts_v20_order(a.kg_nt); Fset = set(F); out_idx, in_idx = incident_index(F)
    masker = EntityMasker.from_graph(F, extra=[], salt=f"nsrag-v24|{name}"); fwd, rev = masker._fwd, masker._rev
    mk = lambda e: fwd.get(e, e); um = lambda t: rev.get(t, t)
    # ---- frozen prompts and index ----
    P = {}
    for l in open(os.path.join(a.frozen_dir, f"ic_prompts_{name}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r["vis"] == "m" and r["arm"] in ("G1", "N1"): P[(r["qid"], r["arm"])] = r["prompt"]
    idx = {}
    for l in open(os.path.join(a.build, f"prompt_index_{name}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if str(r["cond"]).endswith("m"): idx.setdefault(r["qid"], r)
    qids = sorted(q for q in idx if (q, "G1") in P)
    rows = {}
    for q in qids:
        r = idx[q]; qline = P[(q, "G1")].split("QUESTION:\n", 1)[1].split("\n", 1)[0]
        toks = [t for t in TOK.findall(qline) if t in rev]
        topic = um(toks[0]) if toks else None
        rows[q] = {"set": r["set"], "batch": str(r["batch"]), "relation": r["relation"], "hard": um(r["hard"]), "hard_m": r["hard"], "topic": topic}
    # ---- removed facts per batch ----
    removed = defaultdict(set)
    for q, r in rows.items():
        if r["set"] != "ORIG": removed[(r["set"], r["batch"])].add((r["topic"], r["relation"], r["hard"]))
    orig_exact = False
    if a.test_questions:
        removed[("ORIG", "0")] = {canonical_fact(x["head"]) for x in json.load(open(a.test_questions, encoding="utf-8"))}; orig_exact = True
    else:
        removed[("ORIG", "0")] = {(r["topic"], r["relation"], r["hard"]) for r in rows.values() if r["set"] == "ORIG"}
    # ---- PPR machinery ----
    ents = sorted({x for s, _, o in F for x in (s, o)}); eid = {e: i for i, e in enumerate(ents)}; n = len(ents)
    Fl = sorted(Fset, key=lambda x: (x[1], x[0], x[2])); S_ = np.array([eid[s] for s, _, _ in Fl]); O_ = np.array([eid[o] for _, _, o in Fl])
    fpos = {f: i for i, f in enumerate(Fl)}

    def transition(excl):
        keep = np.ones(len(Fl), bool)
        for f in excl:
            i = fpos.get(f)
            if i is not None: keep[i] = False
        s, o = S_[keep], O_[keep]
        A = sparse.coo_matrix((np.ones(2 * len(s)), (np.r_[s, o], np.r_[o, s])), shape=(n, n)).tocsr()
        deg = np.asarray(A.sum(axis=1)).ravel(); inv = np.where(deg > 0, 1.0 / np.maximum(deg, 1), 0.0)
        return (sparse.diags(inv) @ A).T.tocsr(), keep

    def ppr_top(T, keep, seed):
        if seed not in eid: return []
        e = np.zeros(n); e[eid[seed]] = 1.0; p = e.copy()
        for _ in range(ITERS): p = (1 - DAMP) * e + DAMP * (T @ p)
        sc = np.where(keep, p[S_] + p[O_], -1.0)
        top = np.argpartition(-sc, min(64, len(sc) - 1))[:64]
        top = sorted(top, key=lambda i: (-round(float(sc[i]), 12), Fl[i][1], Fl[i][0], Fl[i][2]))
        return [Fl[i] for i in top if sc[i] > 0][:K]

    def relfirst(topic, rel, excl):
        facts = []
        for r_, objs in out_idx.get(topic, {}).items(): facts += [(topic, r_, o) for o in objs if (topic, r_, o) not in excl]
        for r_, subs in in_idx.get(topic, {}).items(): facts += [(s, r_, topic) for s in subs if (s, r_, topic) not in excl]
        return sorted(set(facts), key=lambda x: (x[1] != rel, x[1], x[0], x[2]))[:K]

    T0, keep0 = transition(set())
    res, ctx_out, gate_bad = [], [], []
    by_batch = defaultdict(list)
    for q, r in rows.items(): by_batch[(r["set"], r["batch"])].append(q)
    for (st, b), qs in sorted(by_batch.items()):
        rem = removed[(st, b)]; T1, keep1 = transition(rem)
        for q in sorted(qs):
            r = rows[q]; topic, rel, hard = r["topic"], r["relation"], r["hard"]
            frozen_decl = [l for l in body(P[(q, "G1")]) if l.startswith("DECLARED")]
            shown = [fields(l) for l in body(P[(q, "N1")]) if l.startswith("INFERRED")]
            shown = [(um(s), p, um(o)) for s, p, o in shown]
            ctxs = {"ONEHOP": {"G1": onehop(topic, out_idx, in_idx, rem), "G0": onehop(topic, out_idx, in_idx, set())},
                    "RELFIRST": {"G1": relfirst(topic, rel, rem), "G0": relfirst(topic, rel, set())},
                    "PPR": {"G1": ppr_top(T1, keep1, topic), "G0": ppr_top(T0, keep0, topic)}}
            mine = ["DECLARED | %s | %s | %s" % (mk(s), p, mk(o)) for s, p, o in ctxs["ONEHOP"]["G1"]]
            if mine != frozen_decl: gate_bad.append(q)
            n_shown_base = len(shown)
            row = {"kg": name, "qid": q, "set": st, "batch": b, "relation": rel, "n_shown_N1": n_shown_base, "onehop_reproduced": mine == frozen_decl}
            for ret, cc in ctxs.items():
                d1, d0 = cc["G1"], cc["G0"]
                in1 = any(hard in (f[0], f[2]) for f in d1); in0 = any(hard in (f[0], f[2]) for f in d0)
                cap = 12 - len(d1); base_cap = 12 - len(ctxs["ONEHOP"]["G1"])
                sh = shown[:cap] if cap <= base_cap else shown          # candidats au-dela du plafond de la campagne inconnus : jamais ajoutes
                expo = any(hard in (f[0], f[2]) for f in sh)
                row.update({f"{ret}_ans_G1": int(in1), f"{ret}_ans_G0": int(in0), f"{ret}_exposed": int(expo), f"{ret}_reintro": int(expo and not in1),
                            f"{ret}_n_decl_G1": len(d1), f"{ret}_cand_capped": int(cap > base_cap and len(shown) == base_cap)})
                ctx_out.append({"kg": name, "qid": q, "retriever": ret, "G1": ["DECLARED | %s | %s | %s" % (mk(s), p, mk(o)) for s, p, o in d1],
                                "G0": ["DECLARED | %s | %s | %s" % (mk(s), p, mk(o)) for s, p, o in d0]})
            res.append(row)
        print(f"[{name}] {st} lot {b}: {len(qs)} questions ({time.time() - t0:.0f} s)", flush=True)
    # ---- synthesis ----
    N = len(res); summ = {}
    for ret in ("ONEHOP", "RELFIRST", "PPR"):
        summ[ret] = {k: sum(x[f"{ret}_{k}"] for x in res) for k in ("ans_G1", "ans_G0", "exposed", "reintro", "cand_capped")}
        summ[ret].update({k + "_pct": round(100 * summ[ret][k] / N, 1) for k in ("ans_G1", "ans_G0", "exposed", "reintro")})
    trans = {}
    for ret in ("RELFIRST", "PPR"):
        trans[ret] = {"G1_gagnees": sum(x[f"{ret}_ans_G1"] > x["ONEHOP_ans_G1"] for x in res), "G1_perdues": sum(x[f"{ret}_ans_G1"] < x["ONEHOP_ans_G1"] for x in res),
                      "G0_gagnees": sum(x[f"{ret}_ans_G0"] > x["ONEHOP_ans_G0"] for x in res), "G0_perdues": sum(x[f"{ret}_ans_G0"] < x["ONEHOP_ans_G0"] for x in res)}
    gates = {"questions": N, "onehop_G1_non_reproduits": len(gate_bad), "exemples": gate_bad[:5], "ORIG_faits_retires_exacts": orig_exact,
             "ONEHOP_ans_G1_attendu": EXPECT_G1.get(name), "ONEHOP_ans_G1": summ["ONEHOP"]["ans_G1"], "ONEHOP_ans_G0_attendu": EXPECT_G0.get(name), "ONEHOP_ans_G0": summ["ONEHOP"]["ans_G0"],
             "ONEHOP_reintro_attendu": EXPECT_R.get(name), "ONEHOP_reintro": summ["ONEHOP"]["reintro"]}
    ok = (not gate_bad and summ["ONEHOP"]["ans_G1"] == EXPECT_G1.get(name) and summ["ONEHOP"]["ans_G0"] == EXPECT_G0.get(name) and summ["ONEHOP"]["reintro"] == EXPECT_R.get(name))
    out = {"kg": name, "statut": "descriptif, sans LLM ; porte " + ("PASSEE" if ok else "ECHOUEE"), "parametres": {"K": K, "ppr_damping": DAMP, "ppr_iterations": ITERS, "contexte_max": 12},
           "portes": gates, "synthese": summ, "transitions_vs_ONEHOP": trans, "entrees_sha256": {"graphe": sha(a.kg_nt), "ic_prompts": sha(os.path.join(a.frozen_dir, f"ic_prompts_{name}.jsonl")),
           "prompt_index": sha(os.path.join(a.build, f"prompt_index_{name}.jsonl")), "test_questions": sha(a.test_questions) if a.test_questions else None, "er_lite.py": sha(__file__)},
           "secondes": round(time.time() - t0, 1)}
    json.dump(out, open(os.path.join(a.out, f"ER_LITE_{name}.json"), "w"), indent=1, ensure_ascii=False)
    with open(os.path.join(a.out, f"ER_LITE_QUESTIONS_{name}.csv"), "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=list(res[0])); w.writeheader(); w.writerows(res)
    with open(os.path.join(a.out, f"ER_CONTEXTS_{name}.jsonl"), "w", encoding="utf-8") as f:
        for c in ctx_out: f.write(json.dumps(c, ensure_ascii=False) + "\n")
    print(json.dumps(out, indent=1, ensure_ascii=False))
    sys.exit(0 if ok else 2)


if __name__ == "__main__":
    main()
