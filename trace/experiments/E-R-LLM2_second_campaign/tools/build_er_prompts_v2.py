#!/usr/bin/env python3
"""E-R-LLM2 : prompts des bras G1, N1, SA, SP (et G0 si les prompts A2 sont fournis) pour un retriever donne. AUCUN LLM.
Derive de build_er_prompts.py (7bdb62d6) : chaque prompt est le prompt fige de la campagne dont SEULES les lignes DECLARED sont remplacees,
dans l'ordre, par les lignes du retriever (ER_CONTEXTS_<KG>.jsonl, sortie gelee de er_lite.py). Texte systeme, question, lignes INFERRED,
statuts et ordre : inchanges.
Politique de longueur (protocole PROTOCOL_ER_LLM2 §4.3) : k = nombre de lignes DECLARED du prompt fige ; le retriever fournit ses k premieres lignes.
Si le retriever en fournit moins que k, le prompt n'est pas ecrit (porte, code 2). Les lignes retirees par la troncature sont comptees.
Portes bloquantes (code 2) : reproduction ONEHOP a l'octet (meme sha) pour chaque question et bras ; sha = sha256(prompt)[:16].
Usage : python3 -I build_er_prompts_v2.py --kg KG --frozen-prompts ic_prompts_KG.jsonl --contexts ER_CONTEXTS_KG.jsonl --retriever RELFIRST|PPR --out DIR
        [--a2-prompts ic_prompts_A2_KG.jsonl]   (ajoute G0, construit sur le contexte G0 du retriever)"""
import argparse, hashlib, json, os, sys
CTX = "\n\nCONTEXT:\n"
SUFFIX = {"RELFIRST": "R", "PPR": "P"}
def sha16(p): return hashlib.sha256(p.encode()).hexdigest()[:16]
def shaf(p): return hashlib.sha256(open(p, "rb").read()).hexdigest()
def swap(prompt, new_decl):
    head, sep, body = prompt.rpartition(CTX)
    lines = [] if body == "(none)" else body.split("\n")
    k = sum(l.startswith("DECLARED") for l in lines)
    if len(new_decl) < k: return None, 0
    it = iter(new_decl[:k])
    out = [next(it) if l.startswith("DECLARED") else l for l in lines]
    return head + CTX + ("\n".join(out) if out else "(none)"), len(new_decl) - k
def main():
    ap = argparse.ArgumentParser()
    for k in ("kg", "frozen-prompts", "contexts", "retriever", "out"): ap.add_argument("--" + k, required=True)
    ap.add_argument("--a2-prompts", default=None)
    a = ap.parse_args(); kg, ret = a.kg, a.retriever; sfx = SUFFIX[ret]
    jobs = [(a.frozen_prompts, ("G1", "N1", "SA", "SP"), "G1")]
    if a.a2_prompts: jobs.append((a.a2_prompts, ("G0",), "G0"))
    C = {}
    for l in open(a.contexts, encoding="utf-8"):
        r = json.loads(l); C[(r["qid"], r["retriever"])] = r
    rows, bad_repro, too_short, truncated = [], [], [], 0
    for path, arms, graph in jobs:
        for l in open(path, encoding="utf-8"):
            r = json.loads(l)
            if r.get("vis") != "m" or r["arm"] not in arms: continue
            q, arm = r["qid"], r["arm"]
            if sha16(r["prompt"]) != r["sha"]: sys.exit(f"REFUSE : prompt fige altere {q} {arm}")
            base, _ = swap(r["prompt"], C[(q, "ONEHOP")][graph])
            if base is None or sha16(base) != r["sha"]: bad_repro.append((q, arm)); continue
            new, cut = swap(r["prompt"], C[(q, ret)][graph])
            if new is None: too_short.append((q, arm)); continue
            truncated += cut > 0
            rows.append({"qid": q, "arm": arm + sfx, "sha": sha16(new), "prompt": new, "frozen_arm": arm, "frozen_sha": r["sha"], "retriever": ret, "lines_cut": cut})
    os.makedirs(os.path.join(a.out, kg), exist_ok=True)
    with open(os.path.join(a.out, kg, f"ef_prompts_{kg}.jsonl"), "w", encoding="utf-8") as f:
        for r in rows: f.write(json.dumps(r, ensure_ascii=False) + "\n")
    arms_out = sorted({r["arm"] for r in rows})
    rep = {"kg": kg, "retriever": ret, "prompts": len(rows), "distincts": len({r["sha"] for r in rows}),
           "identiques_au_prompt_fige": sum(r["sha"] == r["frozen_sha"] for r in rows),
           "a_generer_distincts": len({r["sha"] for r in rows if r["sha"] != r["frozen_sha"]}),
           "par_bras": {b: sum(r["arm"] == b for r in rows) for b in arms_out},
           "prompts_tronques": truncated, "reproduction_ONEHOP_echouee": len(bad_repro), "exemples_reproduction": bad_repro[:5],
           "retriever_trop_court": len(too_short), "exemples_trop_court": too_short[:5],
           "contexts_sha256": shaf(a.contexts), "frozen_prompts_sha256": shaf(a.frozen_prompts),
           "a2_prompts_sha256": shaf(a.a2_prompts) if a.a2_prompts else None}
    json.dump(rep, open(os.path.join(a.out, kg, f"ER_PROMPTS_REPORT_{kg}.json"), "w"), indent=1, ensure_ascii=False)
    print(json.dumps(rep, indent=1, ensure_ascii=False))
    sys.exit(2 if bad_repro or too_short else 0)
if __name__ == "__main__": main()
