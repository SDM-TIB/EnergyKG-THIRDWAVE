#!/usr/bin/env python3
"""Protocol v1.5 par.16.1: classify each CONFIRMATORY contrast into SUPPORTED / SUPPORTED_BUT_NEGLIGIBLE / EQUIVALENT / INCONCLUSIVE.
No LLM, no graph. Reads delta ONLY from the SIGNED decisions file (analysis_parameters); refuses to run otherwise.
Usage: python3 -I classify_contrasts.py DECISIONS.json CONTRASTS.json OUT.json
CONTRASTS.json: {"family": ["FrenchRoyalty:SA-SP", ...], "contrasts": {"FrenchRoyalty:SA-SP": {"d": [per-question paired differences, A minus B]}, ...}}
 - family = the frozen confirmatory family (Holm over all of it; a missing or extra contrast is an error).
 - SUPPORTED family test: two-sided paired sign-flip p, Holm-adjusted, alpha 0.05. Intervals: paired percentile bootstrap (I95 and I90 of the mean difference, 10000 resamples, seed 42).
 - EQUIVALENT only if the 90% interval lies inside [-delta, +delta] AND the contrast is not SUPPORTED.
Non-supported never means 'no effect': INCONCLUSIVE is the default."""
import sys, json
import numpy as np
ALPHA, BOOT, SEED = 0.05, 10000, 42

def boot_ci(d, level):
    d = np.asarray(d, float); m = d[np.random.default_rng(SEED).integers(0, len(d), size=(BOOT, len(d)))].mean(1)
    a = (1 - level) / 2 * 100
    return float(np.percentile(m, a)), float(np.percentile(m, 100 - a))

def sign_flip_p(d, n_perm=20000):
    d = np.asarray(d, float); d = d[d != 0]; n = len(d)
    if n == 0: return 1.0
    obs = abs(d.sum())
    if n <= 16:
        s = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1) * 2 - 1
        return float((np.abs(s @ d) >= obs - 1e-12).mean())
    rng = np.random.default_rng(SEED); cnt = 0
    for _ in range(n_perm // 1000):
        s = rng.choice([-1.0, 1.0], size=(1000, n)); cnt += int((np.abs(s @ d) >= obs - 1e-12).sum())
    tot = (n_perm // 1000) * 1000
    return float((cnt + 1) / (tot + 1))

def holm(ps):
    order = sorted(range(len(ps)), key=lambda i: ps[i]); adj = [0.0] * len(ps); run = 0.0
    for r, i in enumerate(order):
        run = max(run, min(1.0, (len(ps) - r) * ps[i])); adj[i] = run
    return adj

def classify(supported, i90, delta):
    inside = i90[0] >= -delta and i90[1] <= delta
    if supported: return "SUPPORTED_BUT_NEGLIGIBLE" if inside else "SUPPORTED"
    return "EQUIVALENT" if inside else "INCONCLUSIVE"

def load_delta(dec):
    ap = dec.get("analysis_parameters") or {}
    ok = bool(ap.get("decided_by")) and bool(ap.get("date")) and isinstance(ap.get("equivalence_margin_hits_at_hard"), (int, float)) and 0 < ap["equivalence_margin_hits_at_hard"] < 0.5 \
         and all(isinstance(ap.get(k), str) and ap[k].strip() for k in ("metric", "practical_interpretation", "justification"))
    if not ok: raise SystemExit("ERROR: delta missing or not signed/justified in analysis_parameters: no classification")
    return float(ap["equivalence_margin_hits_at_hard"])

def run(dec, con):
    delta = load_delta(dec); fam = con["family"]; C = con["contrasts"]
    if sorted(fam) != sorted(C): raise SystemExit("ERROR: contrasts differ from the frozen family")
    ps = [sign_flip_p(C[k]["d"]) for k in fam]; adj = holm(ps); out = {}
    for k, p, pa in zip(fam, ps, adj):
        d = np.asarray(C[k]["d"], float); i95 = boot_ci(d, 0.95); i90 = boot_ci(d, 0.90)
        out[k] = {"n": int(len(d)), "mean": float(d.mean()), "I95": i95, "I90": i90, "p": p, "p_holm": pa, "delta": delta, "state": classify(pa < ALPHA, i90, delta)}
    return out

if __name__ == "__main__":
    dec = json.load(open(sys.argv[1])); con = json.load(open(sys.argv[2])); res = run(dec, con)
    json.dump(res, open(sys.argv[3], "w"), indent=1); [print(k, v["state"], round(v["mean"], 4), [round(x, 4) for x in v["I90"]], "p_holm", round(v["p_holm"], 4)) for k, v in res.items()]
