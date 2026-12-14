#!/usr/bin/env python3
"""CONFIRMATORY analysis of the learned fusion: ONE pre-declared run per KG, five PRIMARY contrasts, Holm over the WHOLE pre-declared family (5 contrasts x 3 KGs = 15).

Pre-declared BEFORE the confirmatory runs (Approche_v25 sec. 11, Audit sec. 32):
  runs              : one run per KG, fresh seed 2027 (never used before), N = 1500 (FrenchRoyalty) and 3000 (DB100K, YAGO3-10), random held-out facts
  primary contrasts : F1-F0 (CoPCA estimator), F4-F3 (validity), F4-F4p (validity beyond a PLACEBO partition), F5-F3 (DeltaSHACL), F3-P1 (the whole learned fusion of rule features)
  family            : exactly these 5 contrasts x the 3 KGs = 15 ; Holm, alpha = 0.05 (two-sided sign-flip test of the paired per-question differences)
  decision rule     : SUPPORTED only if the Holm-adjusted p < 0.05 AND the 95% bootstrap interval excludes 0.  Otherwise NOT supported, whatever the point estimate.
  Excluded from the family : the exploratory seeds 42 / 7 / 11 and the author's script test on FrenchRoyalty (seed 2026, N = 1200): they informed the design.
This script REFUSES to run if the family is incomplete (a KG missing, a contrast missing), contains something unexpected, or if a run does not carry the declared seed and N.  A deliberately LIMITED family
(e.g. two KGs, 10 contrasts) must be requested with --kgs and is then labelled LIMITED FAMILY in every output.
    python3 examples/fusion_confirmatory.py ~/audit_confirm                       # the full pre-declared family
    python3 examples/fusion_confirmatory.py ~/audit_confirm --kgs DB100K YAGO3-10  # limited, explicitly
"""
import argparse, json, sys
from pathlib import Path
import pandas as pd
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from nsrag.stats import holm

PRIMARY = ["F1 - F0", "F4 - F3", "F4 - F4p", "F5 - F3", "F3 - P1"]
DECLARED_SEED = 2027
DECLARED_N = {"FrenchRoyalty": 1500, "DB100K": 3000, "YAGO3-10": 3000}
ap = argparse.ArgumentParser(); ap.add_argument("root"); ap.add_argument("--kgs", nargs="*", default=None); ap.add_argument("--allow-undeclared-parameters", action="store_true"); a = ap.parse_args()
root = Path(a.root).expanduser(); expected_kgs = set(a.kgs) if a.kgs else set(DECLARED_N); limited = expected_kgs != set(DECLARED_N)
dirs = {d.parent.name: d for d in sorted((root / "results").glob("*/fusion_confirm"))}
unexpected_kgs = set(dirs) - expected_kgs; missing_kgs = expected_kgs - set(dirs)
if missing_kgs or unexpected_kgs:
    sys.exit(f"INCOMPLETE OR UNEXPECTED FAMILY: missing KGs {sorted(missing_kgs)}, unexpected KGs {sorted(unexpected_kgs)} (expected {sorted(expected_kgs)}). Nothing was computed.")
rows, problems = [], []
for kg in sorted(dirs):
    d = dirs[kg]; T = pd.read_csv(d / "FUSION_PROBE.csv"); C = T[T.contrast.notna() & (T.contrast.astype(str) != "")]
    meta_f = d / "FUSION_META.json"
    if not meta_f.exists(): problems.append(f"{kg}: FUSION_META.json missing (parameters cannot be checked)")
    else:
        m = json.loads(meta_f.read_text())
        if not a.allow_undeclared_parameters and (m["seed"] != DECLARED_SEED or m["n_questions"] < 0.9 * DECLARED_N[kg]):
            problems.append(f"{kg}: seed {m['seed']} / N {m['n_questions']} differ from the declared seed {DECLARED_SEED} / N {DECLARED_N[kg]}")
    for k in PRIMARY:
        r = C[C.contrast.astype(str).str.startswith(k)]
        if len(r) != 1: problems.append(f"{kg}: contrast '{k}' found {len(r)} time(s), expected exactly once"); continue
        r = r.iloc[0]; rows.append(dict(kg=kg, contrast=k, label=str(r.contrast), d=float(r.d), ci_lo=float(r.ci_lo), ci_hi=float(r.ci_hi), p=float(r.p)))
if problems: sys.exit("REFUSED:\n  " + "\n  ".join(problems))
R = pd.DataFrame(rows); assert len(R) == 5 * len(expected_kgs)
adj = holm({f"{r.kg}|{r.contrast}": r.p for r in R.itertuples()})
R["p_holm"] = [adj[f"{r.kg}|{r.contrast}"] for r in R.itertuples()]
R["supported"] = [(r.p_holm < 0.05) and (r.ci_lo > 0 or r.ci_hi < 0) for r in R.itertuples()]
R["family"] = "LIMITED FAMILY (" + ", ".join(sorted(expected_kgs)) + ")" if limited else "full pre-declared family (15)"
R.to_csv(root / "FUSION_CONFIRMATORY.csv", index=False); pd.set_option("display.width", 210)
print(f"{R.family.iloc[0]} : {len(R)} contrasts ; Holm, alpha = 0.05 ; seed {DECLARED_SEED}\n"); print(R[["kg", "label", "d", "ci_lo", "ci_hi", "p", "p_holm", "supported"]].round(5).to_string(index=False))
print("\nSUPPORTED:", int(R.supported.sum()), "of", len(R), "(a non-supported contrast does NOT prove the effect is zero)")
