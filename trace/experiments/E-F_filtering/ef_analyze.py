#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""
E-F : analyse statistique pre-enregistree (aucun LLM). Entree : CSV  kg,backbone,qid,arm,score  (score par question et par bras, issu du scorer fige ; moyenne des repetitions si plusieurs).
Bras attendus : N1, SF, SFP. Population confirmatoire : FrenchRoyalty, questions de la strate dont le placebo SFP est constructible (ensemble S*).
Par socle b : contraste A = SF - N1, contraste B = SF - SFP, appariement par question, hypotheses unilaterales (amelioration).
  p_A, p_B : test de permutation des signes unilateral (exact si le nombre de differences non nulles <= 16, sinon Monte Carlo 100000 tirages, graine 42), p = (1+#{stat_perm >= stat_obs})/(1+B).
  bornes inferieures : bootstrap percentile apparie sur les questions, 10000 reechantillons, graine 42, percentile 5 (borne unilaterale a 95 %).
  Test d'intersection (IUT) : p_b = max(p_A, p_B), rejet si les deux tests rejettent a 0,05 sans correction interne a la paire.
  Holm sur les tests de socle confirmatoires (un seul socle dans la v1.2 : Holm se reduit a 0,05). Autorisation T1 : voir protocole (tous les socles confirmatoires SUPPORTED).
Sortie : JSON + code retour 0.
"""
import argparse, csv, json, sys, itertools, hashlib
import numpy as np

ALPHA, DELTA, B_BOOT, B_MC, SEED, EXACT_MAX = 0.05, 0.03, 10000, 100000, 42, 16


def signflip_p_greater(d, B=B_MC, seed=SEED):
    d = np.asarray(d, float); nz = d[d != 0]; obs = d.sum()
    if len(nz) == 0:
        return 1.0, "exact"
    tol = 1e-12
    if len(nz) <= EXACT_MAX:
        signs = np.array(list(itertools.product((-1, 1), repeat=len(nz))))
        stat = signs @ nz
        return float((stat >= obs - tol).sum() / len(stat)), "exact"
    rng = np.random.default_rng(seed)
    cnt = 0; chunk = 10000; done = 0
    while done < B:
        m = min(chunk, B - done)
        s = rng.choice((-1.0, 1.0), size=(m, len(nz)))
        cnt += int(((s @ nz) >= obs - tol).sum()); done += m
    return (1 + cnt) / (1 + B), "monte_carlo"


def boot_lower(d, B=B_BOOT, seed=SEED, pct=5):
    d = np.asarray(d, float); rng = np.random.default_rng(seed)
    idx = rng.integers(0, len(d), size=(B, len(d)))
    means = d[idx].mean(axis=1)
    return float(np.percentile(means, pct))


def contrast(a, b):
    d = np.asarray(a, float) - np.asarray(b, float)
    p, kind = signflip_p_greater(d)
    return {"n": int(len(d)), "mean_diff": float(d.mean()), "n_nonzero": int((d != 0).sum()), "p_one_sided": p, "p_method": kind, "lower95_one_sided": boot_lower(d)}


def holm(pvals, alpha=ALPHA):
    order = sorted(range(len(pvals)), key=lambda i: pvals[i]); m = len(pvals); rej = [False] * m
    for rank, i in enumerate(order):
        if pvals[i] <= alpha / (m - rank):
            rej[i] = True
        else:
            break
    return rej


def analyse_backbone(rows_b, qids_star):
    S = {a: {r["qid"]: float(r["score"]) for r in rows_b if r["arm"] == a} for a in ("N1", "SF", "SFP")}
    missing = [q for q in qids_star if any(q not in S[a] for a in S)]
    if missing:
        raise ValueError("scores manquants pour %d questions de S* (premier : %s)" % (len(missing), missing[0]))
    q = sorted(qids_star)
    A = contrast([S["SF"][x] for x in q], [S["N1"][x] for x in q]); Bc = contrast([S["SF"][x] for x in q], [S["SFP"][x] for x in q])
    return {"A_SF_minus_N1": A, "B_SF_minus_SFP": Bc, "iut_p": max(A["p_one_sided"], Bc["p_one_sided"]),
            "iut_rejects_at_alpha": A["p_one_sided"] <= ALPHA and Bc["p_one_sided"] <= ALPHA,
            "min_effect": min(A["mean_diff"], Bc["mean_diff"]), "min_lower95": min(A["lower95_one_sided"], Bc["lower95_one_sided"])}


def classify(res_by_backbone):
    names = sorted(res_by_backbone); ps = [res_by_backbone[b]["iut_p"] for b in names]
    rej = holm(ps)
    out = {}
    for b, r in zip(names, rej):
        R = res_by_backbone[b]; R["holm_rejects"] = bool(r)
        R["state"] = ("SUPPORTED" if r and R["min_effect"] >= DELTA else "SUPPORTED_BUT_NEGLIGIBLE" if r else "NOT_SUPPORTED")
        out[b] = R["state"]
    t1 = len(out) >= 1 and all(s == "SUPPORTED" for s in out.values())
    return out, t1


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--scores", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--confirmatory-kg", default="FrenchRoyalty"); ap.add_argument("--confirmatory-backbones", default="Qwen2.5-3B-Instruct", help="liste separee par des virgules ; tout autre socle est descriptif"); ap.add_argument("--stratum-qids", required=True, help="JSON des qids de la strate confirmatoire")
    ap.add_argument("--no-placebo-qids", default=None, help="JSON des qids sans placebo constructible (exclus de S*)")
    a = ap.parse_args()
    rows = list(csv.DictReader(open(a.scores, encoding="utf-8")))
    strat = set(json.load(open(a.stratum_qids))); nop = set(json.load(open(a.no_placebo_qids))) if a.no_placebo_qids else set()
    star = sorted(strat - nop)
    res, desc = {}, {}
    conf = [x for x in a.confirmatory_backbones.split(",") if x]
    present = {r["backbone"] for r in rows if r["kg"] == a.confirmatory_kg}
    if not set(conf) <= present:
        sys.exit("socle confirmatoire absent des scores : %s" % sorted(set(conf) - present))
    for b in conf:
        res[b] = analyse_backbone([r for r in rows if r["kg"] == a.confirmatory_kg and r["backbone"] == b], star)
    states, t1 = classify(res)
    pairs = sorted({(r["kg"], r["backbone"]) for r in rows} - {(a.confirmatory_kg, b) for b in conf})
    for kg, b in pairs:
        if True:
            rb = [r for r in rows if r["kg"] == kg and r["backbone"] == b]; S = {x: {r["qid"]: float(r["score"]) for r in rb if r["arm"] == x} for x in ("N1", "SF", "SFP")}
            common = sorted(set(S["N1"]) & set(S["SF"]))
            desc[f"{kg}|{b}"] = {"n": len(common), "SF_minus_N1": float(np.mean([S["SF"][q] - S["N1"][q] for q in common])) if common else None,
                                  "SF_minus_SFP": (float(np.mean([S["SF"][q] - S["SFP"][q] for q in common if q in S["SFP"]])) if any(q in S["SFP"] for q in common) else None), "note": "descriptif, aucun test"}
    out = {"confirmatory_kg": a.confirmatory_kg, "n_stratum": len(strat), "n_excluded_no_placebo": len(nop & strat), "n_S_star": len(star),
           "alpha": ALPHA, "delta": DELTA, "bootstrap": B_BOOT, "montecarlo": B_MC, "seed": SEED, "results": res, "states": states, "T1_authorised": t1, "descriptive_other_kgs": desc,
           "scores_sha256": hashlib.sha256(open(a.scores, "rb").read()).hexdigest()}
    json.dump(out, open(a.out, "w"), indent=1, ensure_ascii=False)
    print(json.dumps({"states": states, "T1_authorised": t1, "n_S_star": len(star)}, indent=1))


if __name__ == "__main__":
    main()
