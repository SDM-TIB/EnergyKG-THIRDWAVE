#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-R-LLM : prompts des bras G1R, N1R, SAR, SPR (aucun LLM, aucun graphe).
Chaque prompt est le prompt fige correspondant de la campagne (G1, N1, SA, SP ; masque) dont SEULES les lignes DECLARED sont remplacees,
dans l'ordre, par les lignes DECLARED du retriever choisi sur G1 (fichier ER_CONTEXTS_<KG>.jsonl de er_lite.py). Texte systeme, question, lignes INFERRED,
statuts et ordre des lignes INFERRED : inchanges.
Portes bloquantes (code 2) :
  - le remplacement par les lignes ONEHOP reproduit, pour chaque question et chaque bras, le prompt fige a l'octet pres (meme sha) ;
  - le nombre de lignes DECLARED du retriever egale celui du prompt fige (donc memes candidats montres) ;
  - sha = sha256(prompt)[:16] pour chaque prompt ecrit.
Sortie au format de run_ef.py : <out>/<KG>/ef_prompts_<KG>.jsonl (qid, arm, sha, prompt) et ER_PROMPTS_REPORT_<KG>.json.
Usage : python3 -I build_er_prompts.py --kg FrenchRoyalty --frozen-dir G6_OUT_v77 --contexts ER_CONTEXTS_FrenchRoyalty.jsonl --retriever RELFIRST --out ER_PROMPTS
"""
import argparse, hashlib, json, os, sys

CTX = "\n\nCONTEXT:\n"
ARMS = {"G1": "G1R", "N1": "N1R", "SA": "SAR", "SP": "SPR"}


def sha16(p):
    return hashlib.sha256(p.encode()).hexdigest()[:16]


def swap(prompt, new_decl):
    head, sep, body = prompt.rpartition(CTX)
    lines = [] if body == "(none)" else body.split("\n")
    old = [l for l in lines if l.startswith("DECLARED")]
    if len(old) != len(new_decl): return None
    it = iter(new_decl)
    out = [next(it) if l.startswith("DECLARED") else l for l in lines]
    return head + CTX + ("\n".join(out) if out else "(none)")


def main():
    ap = argparse.ArgumentParser()
    for k in ("kg", "frozen-dir", "contexts", "retriever", "out"): ap.add_argument("--" + k, required=True)
    a = ap.parse_args(); kg = a.kg
    P = {}
    for l in open(os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"), encoding="utf-8"):
        r = json.loads(l)
        if r["vis"] == "m" and r["arm"] in ARMS: P[(r["qid"], r["arm"])] = r
    C = {}
    for l in open(a.contexts, encoding="utf-8"):
        r = json.loads(l); C[(r["qid"], r["retriever"])] = r["G1"]
    bad_repro, bad_len, rows = [], [], []
    for (q, arm), r in sorted(P.items()):
        if sha16(r["prompt"]) != r["sha"]: sys.exit(f"REFUSE : prompt fige altere {q} {arm}")
        base = swap(r["prompt"], C[(q, "ONEHOP")])
        if base is None or sha16(base) != r["sha"]: bad_repro.append((q, arm)); continue
        new = swap(r["prompt"], C[(q, a.retriever)])
        if new is None: bad_len.append((q, arm)); continue
        rows.append({"qid": q, "arm": ARMS[arm], "sha": sha16(new), "prompt": new, "frozen_arm": arm, "frozen_sha": r["sha"], "retriever": a.retriever})
    os.makedirs(os.path.join(a.out, kg), exist_ok=True)
    with open(os.path.join(a.out, kg, f"ef_prompts_{kg}.jsonl"), "w", encoding="utf-8") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    rep = {"kg": kg, "retriever": a.retriever, "prompts": len(rows), "distincts": len({r["sha"] for r in rows}),
           "identiques_au_prompt_fige": sum(r["sha"] == r["frozen_sha"] for r in rows),
           "par_bras": {b: sum(r["arm"] == b for r in rows) for b in ARMS.values()},
           "reproduction_ONEHOP_echouee": len(bad_repro), "exemples_reproduction": bad_repro[:5], "longueur_differente": len(bad_len), "exemples_longueur": bad_len[:5],
           "contexts_sha256": hashlib.sha256(open(a.contexts, "rb").read()).hexdigest(),
           "ic_prompts_sha256": hashlib.sha256(open(os.path.join(a.frozen_dir, f"ic_prompts_{kg}.jsonl"), "rb").read()).hexdigest()}
    json.dump(rep, open(os.path.join(a.out, kg, f"ER_PROMPTS_REPORT_{kg}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    sys.exit(2 if bad_repro or bad_len else 0)


if __name__ == "__main__":
    main()
