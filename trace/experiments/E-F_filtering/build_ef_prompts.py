#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-F (addendum A4) : construction des prompts des bras SF et SFP, SANS LLM, a partir des prompts GELES de la campagne integree (ic_prompts_<KG>.jsonl).

  N1  : contexte de la campagne (declares + candidats inferes), prompt masque 'm' gele.
  SA  : N1 + ' | CONSTRAINT_STATUS=<label>' sur chaque ligne INFERRED (gele).
  SF  : N1 dont on retire TOUTES les lignes INFERRED de statut VIOLATES_SHAPE_AS_WRITTEN, sans remplacement, sans suffixe de statut, ordre des autres lignes inchange.
  SFP : placebo de SF : N1 dont on retire, au hasard dans la meme question, autant de lignes INFERRED non signalees que SF en retire (graine fixe), sans suffixe de statut.
Le texte systeme, la question, les lignes DECLARED et l'ordre des lignes restantes sont ceux du prompt N1 gele : aucune reconstruction du pipeline, aucun accès au graphe.
Population de construction : questions de la strate semantique (au moins une ligne INFERRED signalee) = les questions dont SF differe de N1.

Controles (le script sort avec le code 2 si l'un des compteurs bloquants est non nul) :
  - chaque question de la strate a un prompt N1 et un prompt SA masques ; les lignes de SA, privees du suffixe, sont exactement celles de N1 ;
  - SF et SFP : en-tete identique a N1 ; lignes restantes = sous-suite de N1 ; aucune ligne retiree de SF n'est non signalee ; aucune ligne retiree de SFP n'est signalee ;
  - SFP retire autant de lignes que SF ; aucun suffixe CONSTRAINT_STATUS dans SF ni SFP ; sha du prompt = sha256[:16] ;
  - effectifs de la strate = valeurs attendues (A4 : FR 165, YAGO3-10 13, DB100K 5), sinon arret.
Format des lignes annotees : "INFERRED(conf=..) | CONSTRAINT_STATUS=<label> | s | r | o" (le statut suit le premier champ).
Usage : python3 -I build_ef_prompts.py --frozen-dir <dossier des ic_prompts_<KG>.jsonl> --kg FrenchRoyalty --out <dossier de sortie> [--expect-stratum 165] [--seed 42]
"""
import argparse
import collections
import hashlib
import json
import re
import os
import random
import sys

SEP = " | CONSTRAINT_STATUS="   # sous-chaine de detection ; l'analyse se fait par expression reguliere
FLAG = "VIOLATES_SHAPE_AS_WRITTEN"
CTX = "\n\nCONTEXT:\n"
EXPECTED_STRATUM = {"FrenchRoyalty": 165, "YAGO3-10": 13, "DB100K": 5}


def sha16(p):
    return hashlib.sha256(p.encode()).hexdigest()[:16]


def split_prompt(p):
    head, sep, body = p.rpartition(CTX)
    if not sep:
        raise ValueError("pas de bloc CONTEXT")
    return head + CTX, ([] if body == "(none)" else body.split("\n"))


def join_prompt(head, lines):
    return head + ("\n".join(lines) if lines else "(none)")


# Format reel des lignes annotees (build_g6_prompts.annotate puis render) :
#   "INFERRED(conf=0.90) | CONSTRAINT_STATUS=<label> | sujet | relation | objet"
# La mention de statut s'insere apres le premier champ, pas en fin de ligne.
_ANN = re.compile(r"^(INFERRED[^|]*?) \| CONSTRAINT_STATUS=(\S+) \| (.*)$")


def strip_suffix(line):
    m = _ANN.match(line)
    return (m.group(1) + " | " + m.group(3)) if m else line


def status_of(line):
    m = _ANN.match(line)
    return m.group(2) if m else None


def is_inferred(line):
    return line.startswith("INFERRED")


def build_question(qid, n1_prompt, sa_prompt, kg, seed=42):
    """Renvoie (dict de resultats, liste d'erreurs). Pure, testee."""
    errs = []
    h1, n1 = split_prompt(n1_prompt)
    h2, sa = split_prompt(sa_prompt)
    if h1 != h2:
        errs.append("en-tete N1 different de SA")
    if [strip_suffix(l) for l in sa] != n1:
        errs.append("lignes de SA (sans suffixe) differentes de N1")
        return None, errs
    flagged = [i for i, l in enumerate(sa) if is_inferred(l) and status_of(l) == FLAG]
    for i, l in enumerate(sa):
        if is_inferred(l) and status_of(l) is None:
            errs.append("ligne INFERRED sans statut dans SA")
    if not flagged:
        return {"in_stratum": False}, errs
    unflagged = [i for i, l in enumerate(sa) if is_inferred(l) and status_of(l) != FLAG]
    sf_lines = [l for i, l in enumerate(n1) if i not in set(flagged)]
    out = {"in_stratum": True, "n_lines": len(n1), "n_inferred": sum(is_inferred(l) for l in n1), "k_flagged": len(flagged), "n_unflagged_inferred": len(unflagged),
           "SF": join_prompt(h1, sf_lines)}
    if len(unflagged) >= len(flagged):
        rm = set(random.Random(f"{seed}|SFP|{kg}|{qid}").sample(unflagged, len(flagged)))
        out["SFP"] = join_prompt(h1, [l for i, l in enumerate(n1) if i not in rm])
        out["sfp_removed"] = sorted(rm)
    else:
        out["SFP"] = None                                   # placebo non constructible : question exclue de SF-SFP, rapportee
    out["sf_removed"] = flagged
    return out, errs


def check_arm(n1_prompt, arm_prompt, removed_idx, flagged_idx, unflagged_idx, name):
    """Controles de construction d'un bras par rapport a N1. Renvoie la liste des erreurs."""
    errs = []
    h1, n1 = split_prompt(n1_prompt)
    h2, ar = split_prompt(arm_prompt)
    if h1 != h2:
        errs.append(f"{name}: en-tete different de N1")
    if SEP in arm_prompt:
        errs.append(f"{name}: suffixe CONSTRAINT_STATUS present")
    keep = [l for i, l in enumerate(n1) if i not in set(removed_idx)]
    if ar != keep:
        errs.append(f"{name}: lignes restantes differentes de N1 moins les lignes retirees")
    allowed = set(flagged_idx) if name == "SF" else set(unflagged_idx)
    if not set(removed_idx) <= allowed:
        errs.append(f"{name}: ligne retiree hors de la classe attendue")
    if name == "SF" and set(removed_idx) != set(flagged_idx):
        errs.append("SF: toutes les lignes signalees ne sont pas retirees")
    return errs


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--frozen-dir", required=True); ap.add_argument("--kg", required=True, choices=sorted(EXPECTED_STRATUM)); ap.add_argument("--out", required=True)
    ap.add_argument("--expect-stratum", type=int, default=None); ap.add_argument("--seed", type=int, default=42)
    a = ap.parse_args()
    exp = a.expect_stratum if a.expect_stratum is not None else EXPECTED_STRATUM[a.kg]
    path = os.path.join(a.frozen_dir, f"ic_prompts_{a.kg}.jsonl")
    rows = [json.loads(l) for l in open(path, encoding="utf-8") if l.strip()]
    for r in rows:
        if sha16(r["prompt"]) != r["sha"]:
            sys.exit("ERREUR : prompt gele altere (sha) : %s %s" % (r["qid"], r["arm"]))
    P = collections.defaultdict(dict)
    for r in rows:
        if r["vis"] == "m":
            P[r["qid"]][r["arm"]] = r
    errors, built, rep = [], [], collections.Counter()
    strat, no_placebo = [], []
    for qid in sorted(P):
        if "N1" not in P[qid] or "SA" not in P[qid]:
            errors.append(f"{qid}: N1 ou SA masque absent"); continue
        res, errs = build_question(qid, P[qid]["N1"]["prompt"], P[qid]["SA"]["prompt"], a.kg, a.seed)
        errors += [f"{qid}: {e}" for e in errs]
        if res is None or not res["in_stratum"]:
            continue
        strat.append(qid)
        _, sa_lines = split_prompt(P[qid]["SA"]["prompt"])
        flagged = res["sf_removed"]; unflagged = [i for i, l in enumerate(sa_lines) if is_inferred(l) and status_of(l) != FLAG]
        errors += [f"{qid}: {e}" for e in check_arm(P[qid]["N1"]["prompt"], res["SF"], res["sf_removed"], flagged, unflagged, "SF")]
        built.append({"qid": qid, "arm": "SF", "vis": "m", "sha": sha16(res["SF"]), "prompt": res["SF"], "k_removed": len(res["sf_removed"])})
        if res["SFP"] is None:
            no_placebo.append(qid)
        else:
            errors += [f"{qid}: {e}" for e in check_arm(P[qid]["N1"]["prompt"], res["SFP"], res["sfp_removed"], flagged, unflagged, "SFP")]
            if len(res["sfp_removed"]) != len(res["sf_removed"]):
                errors.append(f"{qid}: SFP retire un nombre de lignes different de SF")
            built.append({"qid": qid, "arm": "SFP", "vis": "m", "sha": sha16(res["SFP"]), "prompt": res["SFP"], "k_removed": len(res["sfp_removed"])})
        rep["lines_removed_SF"] += len(res["sf_removed"])
        if res["n_inferred"] == res["k_flagged"]:
            rep["SF_has_no_inferred_line"] += 1
    frozen_sha = {r["sha"] for r in rows}
    uniq = {b["sha"] for b in built}
    summary = {"kg": a.kg, "frozen_file": path, "frozen_file_sha256": hashlib.sha256(open(path, "rb").read()).hexdigest(), "seed": a.seed,
               "stratum_questions": len(strat), "expected_stratum": exp, "stratum_equals_expected": len(strat) == exp,
               "SF_prompts": sum(b["arm"] == "SF" for b in built), "SFP_prompts": sum(b["arm"] == "SFP" for b in built), "questions_without_placebo": no_placebo,
               "unique_new_prompts": len(uniq), "new_prompts_equal_to_a_frozen_prompt": len(uniq & frozen_sha),
               "SF_without_any_inferred_line": rep["SF_has_no_inferred_line"], "construction_errors": len(errors), "errors_sample": errors[:5]}
    os.makedirs(a.out, exist_ok=True)
    op = os.path.join(a.out, f"ef_prompts_{a.kg}.jsonl")
    with open(op, "w", encoding="utf-8") as f:
        for b in built:
            f.write(json.dumps(b, ensure_ascii=False) + "\n")
    summary["ef_prompts_sha256"] = hashlib.sha256(open(op, "rb").read()).hexdigest()
    json.dump(summary, open(os.path.join(a.out, f"EF_PROMPT_AUDIT_{a.kg}.json"), "w"), indent=1, ensure_ascii=False)
    json.dump(strat, open(os.path.join(a.out, f"ef_stratum_qids_{a.kg}.json"), "w"))
    print(json.dumps(summary, indent=1, ensure_ascii=False))
    if errors or not summary["stratum_equals_expected"]:
        print("ATTENTION : controle bloquant en echec (erreurs de construction ou effectif de la strate different de la valeur attendue) ; ne pas lancer l'experience.")
        sys.exit(2)


if __name__ == "__main__":
    main()
