#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
CoNSRAG-IC : recalcul de la portée de RQ2, sans LLM.

Pour chaque question des lots ORIG, EXT et RND, le script rejoue le constructeur de contextes v24
(mêmes questions, mêmes faits retirés, mêmes règles, mêmes groundings) et mesure :
  - la production    : candidats sortis du moteur, avant la coupure à 12 lignes ;
  - l'exposition     : candidats montrés dans le contexte ;
  - l'apport         : entité réponse présente dans un candidat montré mais absente du contexte déclaré G1 ;
  - G0               : rang du fait retiré parmi les faits incidents, et présence de l'entité réponse dans G0.

Usage (exemple, FrenchRoyalty) :
  python3 -I rq2_recompute.py --pkg .../nsrag_new9/nsrag_v22 --kg FrenchRoyalty \
      --nt .../french_royalty.nt --rules .../E8_PCA_valid_invalid_FrenchRoyalty.csv \
      --artifacts .../artifacts/FrenchRoyalty --out ./rq2_FrenchRoyalty

--artifacts : dossier qui contient groundings_E2.json et test_questions.json.
Aucun appel LLM. Aucune écriture dans les dossiers de la campagne.
"""
import argparse
import csv
import hashlib
import json
import os
import sys
import time
from collections import Counter

PKG_SHA_AUDITS = "82e9bfcc63afa188bb487fbec68421d8b670105d3feec52a2f65ecc3a64726b0"
CAP_RND_DEFAULT = {"FrenchRoyalty": 300, "YAGO3-10": 300, "DB100K": 100}   # Protocole v24 : plafond de groundings pour RND
# Rejeu de l'audit naturel (NATURAL_AUDIT_*.json) : valeurs de contrôle
EXPECTED = {
    "FrenchRoyalty": {"questions": {"ORIG": 100, "EXT": 31, "RND": 1000}, "with_candidate": {"ORIG": 80, "EXT": 25, "RND": 947}, "answer_in_candidate": {"ORIG": 39, "EXT": 14, "RND": 184}},
    "YAGO3-10":      {"questions": {"ORIG": 100, "EXT": 60, "RND": 400},  "with_candidate": {"ORIG": 31, "EXT": 16, "RND": 12},  "answer_in_candidate": {"ORIG": 4, "EXT": 4, "RND": 1}},
    "DB100K":        {"questions": {"ORIG": 100, "EXT": 1000, "RND": 1000}, "with_candidate": {"ORIG": 55, "EXT": 623, "RND": 111}, "answer_in_candidate": {"ORIG": 18, "EXT": 171, "RND": 10}},
}
CONTEXT_MAX = 12


def sha_file(p):
    h = hashlib.sha256()
    with open(p, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def pkg_fingerprint(pkg):
    """Même calcul que audit_g3_g5.py (package_py_files_sha256)."""
    h = hashlib.sha256()
    files = sorted(os.path.join(dp, fn) for dp, _, fns in os.walk(os.path.join(pkg, "nsrag")) for fn in fns if fn.endswith(".py"))
    for f in files:
        h.update(os.path.relpath(f, pkg).encode())
        h.update(sha_file(f).encode())
    return h.hexdigest(), len(files)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--pkg", required=True, help="dossier qui contient le paquet nsrag (ex. nsrag_new9/nsrag_v22)")
    ap.add_argument("--kg", required=True, choices=sorted(CAP_RND_DEFAULT))
    ap.add_argument("--nt", required=True)
    ap.add_argument("--rules", required=True)
    ap.add_argument("--artifacts", required=True)
    ap.add_argument("--out", required=True)
    ap.add_argument("--n-ext", type=int, default=1000)
    ap.add_argument("--n-rnd", type=int, default=1000)
    ap.add_argument("--cap-rnd", type=int, default=None)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--sets", default="ORIG,EXT,RND")
    a = ap.parse_args()
    cap_rnd = a.cap_rnd if a.cap_rnd is not None else CAP_RND_DEFAULT[a.kg]
    sets = tuple(x for x in a.sets.split(",") if x)
    pkg = os.path.abspath(a.pkg)
    os.makedirs(a.out, exist_ok=True)

    fp, nfiles = pkg_fingerprint(pkg)
    print("paquet :", pkg, "|", nfiles, "fichiers |", fp[:16], "| identique aux audits G3-G5 :", fp == PKG_SHA_AUDITS, flush=True)
    sys.path.insert(0, pkg)
    from nsrag import v24 as V
    from nsrag.kg import local_name
    from nsrag.evidence import semantic_facts_v20_order
    if not os.path.abspath(V.__file__).startswith(pkg):
        sys.exit("ERREUR : nsrag.v24 est importé depuis %s, pas depuis %s" % (V.__file__, pkg))
    print("constantes :", (V.MAX_DECLARED, V.CONTEXT_MAX, V.MAX_INFERRED), flush=True)

    # graphe complet : sert à G0 et au rang du fait retiré
    facts_all = semantic_facts_v20_order(a.nt)
    out_idx, in_idx = V.incident_index(facts_all)

    # capture de la liste complète des candidats produits (avant la coupure du contexte)
    buf = []
    orig = V.ns_retrieve_like

    def wrapped(*args, **kw):
        r = orig(*args, **kw)
        buf.append([tuple(c["head"]) for c in r])
        return r
    V.ns_retrieve_like = wrapped

    rows_out = []

    def ents(facts):
        return {x for f in facts for x in (f[0], f[2])}

    def hook(origin, batch, rows, removed, recs):
        calls = list(buf)
        buf.clear()
        if len(calls) != len(rows):
            sys.exit("ERREUR : %d appels du générateur pour %d questions (lot %s %s). Le correctif de capture ne s'applique pas." % (len(calls), len(rows), origin, batch))
        for q, produced in zip(rows, calls):
            qid = q["question_id"]
            r = recs[qid]
            topic = q["topic_entity"]
            hard = local_name(q["hard_answer"])
            gold = {local_name(x) for x in (q.get("gold_answers") or [])} | {hard}
            declared = [tuple(f) for f in r["declared"]]
            shown = [tuple(f) for f, _ in r["inferred"]]
            head = tuple(q["head"]) if q.get("head") else (topic, q["relation"], hard)
            incident = V.onehop(topic, out_idx, in_idx, set(), k=10 ** 9)
            rank = (incident.index(head) + 1) if head in incident else None
            g0 = V.onehop(topic, out_idx, in_idx, set())
            d_e, s_e, p_e, g0_e = ents(declared), ents(shown), ents(produced), ents(g0)
            in_g1, in_shown, in_prod, in_g0 = hard in d_e, hard in s_e, hard in p_e, hard in g0_e
            rows_out.append({
                "kg": a.kg, "set": origin, "batch": batch, "qid": qid, "relation": q["relation"], "topic": topic, "answer": hard,
                "n_incident": len(incident), "head_rank_in_complete_graph": rank,
                "n_declared": len(declared), "E_effective": CONTEXT_MAX - len(declared),
                "n_produced": len(produced), "n_shown": len(shown),
                "answer_in_G0": int(in_g0), "answer_in_G1": int(in_g1),
                "answer_in_produced_candidate": int(in_prod), "answer_in_shown_candidate": int(in_shown),
                "answer_reintroduced": int(in_shown and not in_g1),
                "answer_lost_by_context_cut": int(in_prod and not in_shown and not in_g1),
                "answer_in_N1": int(in_g1 or in_shown),
                "any_gold_in_G1": int(bool(gold & d_e)), "any_gold_in_shown_candidate": int(bool(gold & s_e)),
                "any_gold_reintroduced": int(bool(gold & s_e) and not bool(gold & d_e)),
            })
        print("lot %s %s : %d questions (%.0f s)" % (origin, batch, len(rows), time.time() - t0), flush=True)

    t0 = time.time()
    V.build_kg(a.kg, a.nt, a.rules, a.artifacts, n_ext=a.n_ext, n_rnd=a.n_rnd, cap_rnd=cap_rnd, seed=a.seed, log=print, only=set(sets), on_batch=hook)
    if not rows_out:
        sys.exit("ERREUR : aucune ligne produite.")

    cols = list(rows_out[0].keys())
    path_csv = os.path.join(a.out, "RQ2_per_question_%s.csv" % a.kg)
    with open(path_csv, "w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=cols)
        w.writeheader()
        w.writerows(rows_out)

    def block(rs):
        n = len(rs)
        s = lambda k: sum(r[k] for r in rs)
        rate = lambda k: round(s(k) / n, 4) if n else None
        return {
            "questions": n,
            "production_n_produced_gt0": sum(1 for r in rs if r["n_produced"] > 0),
            "exposition_n_shown_gt0": sum(1 for r in rs if r["n_shown"] > 0),
            "answer_in_G0": s("answer_in_G0"), "answer_in_G0_rate": rate("answer_in_G0"),
            "G0_miss_with_head_rank_gt_8": sum(1 for r in rs if not r["answer_in_G0"] and r["head_rank_in_complete_graph"] and r["head_rank_in_complete_graph"] > 8),
            "G0_miss_other": sum(1 for r in rs if not r["answer_in_G0"] and not (r["head_rank_in_complete_graph"] and r["head_rank_in_complete_graph"] > 8)),
            "answer_in_G1": s("answer_in_G1"), "answer_in_G1_rate": rate("answer_in_G1"),
            "answer_in_shown_candidate": s("answer_in_shown_candidate"), "answer_in_shown_candidate_rate": rate("answer_in_shown_candidate"),
            "answer_in_produced_candidate": s("answer_in_produced_candidate"),
            "answer_reintroduced": s("answer_reintroduced"), "answer_reintroduced_rate": rate("answer_reintroduced"),
            "answer_lost_by_context_cut": s("answer_lost_by_context_cut"),
            "answer_in_N1": s("answer_in_N1"), "answer_in_N1_rate": rate("answer_in_N1"),
            "any_gold_reintroduced": s("any_gold_reintroduced"),
            "E_effective_distribution": dict(sorted(Counter(r["E_effective"] for r in rs).items())),
        }

    summary = {"kg": a.kg, "package_sha256": fp, "package_matches_audits": fp == PKG_SHA_AUDITS,
               "constants": [V.MAX_DECLARED, V.CONTEXT_MAX, V.MAX_INFERRED], "cap_rnd": cap_rnd, "seed": a.seed,
               "ALL": block(rows_out)}
    for o in sets:
        summary[o] = block([r for r in rows_out if r["set"] == o])

    # contrôle d'identité et de cohérence
    checks = {
        "identity_reintroduced_eq_shown_and_not_G1": all(r["answer_reintroduced"] == int(r["answer_in_shown_candidate"] and not r["answer_in_G1"]) for r in rows_out),
        "consistency_N1_not_G1_eq_reintroduced": all(int(r["answer_in_N1"] and not r["answer_in_G1"]) == r["answer_reintroduced"] for r in rows_out),
        "shown_subset_of_produced_counts": all(r["n_shown"] <= r["n_produced"] for r in rows_out),
        "shown_within_context_budget": all(r["n_declared"] + r["n_shown"] <= CONTEXT_MAX for r in rows_out),
    }
    exp = EXPECTED.get(a.kg)
    recon = {}
    if exp:
        for o in sets:
            rs = [r for r in rows_out if r["set"] == o]
            recon[o] = {
                "questions": (len(rs), exp["questions"][o]),
                "with_candidate": (sum(1 for r in rs if r["n_shown"] > 0), exp["with_candidate"][o]),
                "answer_in_candidate": (sum(r["answer_in_shown_candidate"] for r in rs), exp["answer_in_candidate"][o]),
            }
        recon_ok = all(v[0] == v[1] for o in recon for v in recon[o].values())
    else:
        recon_ok = None
    summary["checks"] = checks
    summary["reconciliation_with_natural_audit_replay (obtenu, attendu)"] = recon
    summary["reconciliation_ok"] = recon_ok
    path_json = os.path.join(a.out, "RQ2_summary_%s.json" % a.kg)
    with open(path_json, "w", encoding="utf-8") as f:
        json.dump(summary, f, indent=1, ensure_ascii=False)
    print(json.dumps({"ALL": summary["ALL"], "checks": checks, "reconciliation_ok": recon_ok}, indent=1, ensure_ascii=False))
    print("écrit :", path_csv, "et", path_json)
    if not all(checks.values()) or recon_ok is False:
        print("ATTENTION : un contrôle a échoué ; ne pas utiliser ces chiffres avant d'avoir regardé 'checks' et 'reconciliation'.", file=sys.stderr)
        sys.exit(2)


if __name__ == "__main__":
    main()
