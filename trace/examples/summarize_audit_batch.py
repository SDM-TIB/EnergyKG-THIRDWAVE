#!/usr/bin/env python3
"""Reads the output folder of run_audit_batch.sh and writes SUMMARY.md (one page per KG).  Reads only; never recomputes.
The shape audit uses a PRE-DECLARED replication rule: seed 42 is the DISCOVERY sample; a shape is 'replicated useful' (or 'replicated inverted') under a corruption only if seeds 7 AND 11
both give that verdict.  Everything else is 'not replicated'."""
import sys
from pathlib import Path
import pandas as pd

root = Path(sys.argv[1]); R = root / "results"; lines = ["# Audit batch : summary", ""]
import json, re
warn = []
M = root / "MANIFEST.json"
if M.exists():
    m = json.loads(M.read_text()); lines += ["## Manifest", "", f"- code hash: `{m.get('code_hash')}` ; Python {m.get('python')} ; libraries {m.get('libraries')}"]
    for kg, files in m.get("kgs", {}).items():
        lines += [f"- {kg}: " + "; ".join(f"{k} sha256 `{v['sha256'][:12]}…` ({v['bytes']:,} bytes)" for k, v in files.items())]
    lines += [""]
    shp = {kg: {v["sha256"] for k, v in f.items() if "(shapes)" in k} for kg, f in m.get("kgs", {}).items()}
    for kg1 in shp:
        for kg2 in shp:
            if kg1 < kg2 and shp[kg1] and shp[kg1] == shp[kg2]:
                warn.append(f"THE SAME SHAPES FILE IS RECORDED FOR {kg1} AND {kg2}: every shape-dependent result of at least one of them is INVALID")
for lg in sorted((root / "logs").glob("*_08_leakage_s*.log")) + sorted((root / "logs").glob("*_07_leakage_brink.log")):
    mm = re.search(r"violating entities: (\d+) on G_I, (\d+) on G_C, (\d+) in the CoPCA log", lg.read_text(errors="replace"))
    if mm and int(mm.group(1)) == 0 and int(mm.group(3)) > 1000: warn.append(f"{lg.name}: 0 violating entities on G_I against {mm.group(3)} in the CoPCA log (wrong or empty shapes?)")
S = root / "STATUS.tsv"
if S.exists():
    st = pd.read_csv(S, sep="\t")
    last = st.drop_duplicates("step", keep="last")            # the LAST attempt of each step decides
    bad = last[~last.status.isin(["OK", "SKIP_DONE"])]
    lines += ["## Steps (last attempt of each step)", "", "status counts: " + ", ".join(f"{k}={v}" for k, v in last.status.value_counts().items()), ""]
    if len(bad): lines += ["**NOT SUCCESSFUL (do not read their results):**", "", bad[["step", "status", "exit_code", "seconds"]].to_string(index=False), ""]
    cols = ["step", "status", "exit_code", "seconds", "finished_at"]
    lines += [last[cols].to_string(index=False), ""]
def rd(p):
    try: return pd.read_csv(p)
    except Exception: return None
for kg_dir in sorted(R.glob("*")):
    if not kg_dir.is_dir(): continue
    kg = kg_dir.name; lines += [f"## {kg}", ""]
    lat = rd(kg_dir / "latency" / "LATENCY.csv")
    if lat is not None: lines += ["### Real latency", "", lat.T.to_string(header=False), ""]
    # --- shape audit with the replication rule
    rows = []
    for d in sorted(kg_dir.glob("audit_s*_*")):
        seed, mode = d.name.split("_")[1][1:], d.name.split("_")[2]
        T = rd(d / "SHAPE_AUDIT.csv")
        if T is None: continue
        for _, r in T.iterrows(): rows.append(dict(shape=r["shape"], corruption=mode, seed=int(seed), LR=r["LR"], lo=r["LR_lo"], hi=r["LR_hi"], p=r["fisher_p"], n_true=int(r["n_true_in_shape"]), verdict=r["verdict"]))
    if rows:
        A = pd.DataFrame(rows); out = []
        for (sh, mo), g in A.groupby(["shape", "corruption"]):
            v = {int(s): x for s, x in zip(g.seed, g.verdict)}; ind = [v.get(7), v.get(11)]
            rep = ind[0] if ind[0] == ind[1] and ind[0] in ("useful", "inverted") else "not replicated"
            out.append(dict(shape=sh, corruption=mo, seed42_discovery=v.get(42), seed7=v.get(7), seed11=v.get(11), replicated=rep,
                            LR_by_seed=" / ".join(f"{g[g.seed == s].LR.iloc[0]:.2f}" for s in sorted(g.seed)), n_true_by_seed=" / ".join(str(g[g.seed == s].n_true.iloc[0]) for s in sorted(g.seed))))
        Z = pd.DataFrame(out); Z.to_csv(root / f"AUDIT_REPLICATION_{kg}.csv", index=False)
        lines += ["### Shape audit (4,000-fact samples; seed 42 = discovery, seeds 7 and 11 = independent confirmation)", "", Z.to_string(index=False), ""]
    # --- shape subsets
    sub = []
    for d in sorted(kg_dir.glob("subsets_s*")):
        T = rd(d / "SHAPE_SUBSETS_P9.csv")
        if T is not None: T["seed"] = int(d.name.split("_s")[1]); sub.append(T)
    if sub:
        U = pd.concat(sub); keep = [c for c in ["subset", "seed", "invalid_entities", "queries_invalid_topic_and_2plus_cand", "queries_P9_rank_changed_vs_NONE", "multi_cand_score_changed__A_same_shift", "multi_cand_score_changed__B_diff_shift_same_order", "multi_cand_score_changed__C_order_or_ties_changed", "dMRR_P9_minus_P1", "dMRR_vs_NONE", "vs_NONE_ci_lo", "vs_NONE_ci_hi",
                                                  "dMRR_vs_PLACEBO1", "vs_PLACEBO1_ci_lo", "vs_PLACEBO1_ci_hi", "P11_shrunk_vs_NONE", "P11_ci_lo", "P11_ci_hi"] if c in U.columns]
        lines += ["### Validity partition restricted to a shape group (dMRR_vs_NONE = contribution of the validity itself)", "", U[keep].round(4).to_string(index=False), ""]
    # --- learned fusion with the ablation ladder
    fu = []
    for d in sorted(list(kg_dir.glob("fusion_s*")) + list(kg_dir.glob("fusion_confirm"))):
        T = rd(d / "FUSION_PROBE.csv")
        if T is not None and "contrast" in T.columns:
            C = T[T.contrast.notna() & (T.contrast != "")][[c for c in ["contrast", "d", "ci", "p"] if c in T.columns]].copy(); C.insert(0, "run", d.name); fu.append(C)
    if fu: lines += ["### Learned fusion: ablation ladder (paired contrasts, grouped cross-validation, statistics recomputed on G_I)", "", pd.concat(fu).to_string(index=False), ""]
    # --- candidate-level DeltaSHACL
    dr = []
    for d in sorted(kg_dir.glob("deltarerank_*")):
        T = rd(d / "DELTA_RERANK.csv")
        if T is not None: T["run"] = d.name; dr.append(T)
    if dr:
        W = pd.concat(dr); keep = [c for c in ["run", "subset", "queries_with_a_flagged_candidate", "P_hard_given_flagged", "P_hard_given_not_flagged", "dMRR_gate", "gate_ci_lo", "gate_ci_hi", "dMRR_demote", "demote_ci_lo", "demote_ci_hi"] if c in W.columns]
        lines += ["### Candidate-level DeltaSHACL (P(hard|flagged) vs P(hard|not flagged); gate removes flagged candidates, demote ranks them last)", "", W[keep].to_string(index=False), ""]
    # --- estimator decomposition
    dec = []
    for d in sorted(kg_dir.glob("decomp_*")):
        T = rd(d / "ESTIMATOR_DECOMPOSITION.csv")
        if T is not None: T["run"] = d.name; dec.append(T[T.estimator.str.contains("effect|total|unit")])
    if dec: lines += ["### Estimator decomposition (anchor effect, counting-unit effect)", "", pd.concat(dec)[["run", "estimator", "MRR", "ranks_changed_vs_P1"]].to_string(index=False), ""]
    # --- leakage descriptors
    for d in sorted(kg_dir.glob("leakage_*")):
        T = rd(d / "LEAKAGE_DESCRIPTORS.csv")
        if T is not None: lines += [f"### Structural counters ({d.name})", "", T.iloc[0].to_string(), ""]
if warn: lines = lines[:2] + ["## VALIDITY WARNINGS (read first)", ""] + [f"- **{w}**" for w in sorted(set(warn))] + [""] + lines[2:]
(root / "SUMMARY.md").write_text("\n".join(lines), encoding="utf-8"); print(f"written {root / 'SUMMARY.md'}")
