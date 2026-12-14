"""PRE-REGISTERED analysis of E-C (docs/Protocole_E-C_declare_avant_execution.md).  Applied mechanically.

Unit: the QUESTION.  Metric: Hits@Hard (v20 normalisation, as v24).  Paired differences per question; two-sided sign-flip test; paired bootstrap 95 % interval; Holm over the PRIMARY FAMILY.
PRIMARY FAMILY (kind D = detectable distractors; one test per level m in LEVELS):
    EC1  D{m}-SF  minus  D{m}-RF   the differential SHACL check against a random removal of the SAME number of candidates   (the contrast that matters: is it the constraint, or just removing?)
    EC2  D{m}-SF  minus  D{m}-NF   the differential SHACL check against no filter
A contrast is TESTABLE only if at least MIN_EXPOSED questions have a prompt that DIFFERS between the two arms (the filter actually changes what the model sees; "answer present or not" does not apply here, the answer reaches the model through the declared reciprocal fact in every arm).  Non-testable: reported, outside the family.
DECISION: SUPPORTED iff Holm-adjusted p < 0.05 and the 95 % interval excludes 0 (two-sided).  Not supported does NOT prove a null effect.
BREAK-EVEN rho*: the smallest tested level m whose EC1 is SUPPORTED and positive; reported with the observed rate rho = injected / (real + injected) candidates at that level.  If none: "not reached in the tested range".
SECONDARY (never in the family): kind U (undetectable by construction); the oracle OF; damage curve NF(m) - NF(0); natural level M0; strata by whether the hard answer would itself be flagged; filter quality (B) and cost (C).
"""
from __future__ import annotations

import json
from pathlib import Path

import numpy as np
import pandas as pd

from .ec import KINDS, LEVELS
from .stats import holm, paired_bootstrap, sign_flip_p
from .v24_analysis import norm, parse

MIN_EXPOSED = 20


def load_ec(build_dir, name, responses):
    resp = {}
    for line in open(responses, encoding="utf-8"):
        try:
            r = json.loads(line); resp[r["sha"]] = r
        except Exception:
            pass
    rows = []
    for line in open(Path(build_dir) / f"prompt_index_{name}.jsonl", encoding="utf-8"):
        r = json.loads(line); a = resp.get(r["sha"])
        if a is None:
            continue
        rows.append({"qid": r["qid"], "cond": r["cond"], "hit": int(norm(r["hard"]) in parse(a["response"])), "ctx": bool(r["answer_in_ctx"]), "sha": r["sha"], "unknown": int(str(a["response"]).strip().upper().startswith("UNKNOWN")),
                     "n_real": r["n_real"], "n_injected": r["n_injected"], "n_shown": r["n_inferred_shown"], "n_inj_shown": r["n_injected_shown"], "hard_flag": r["hard_would_be_flagged"]})
    return pd.DataFrame(rows)


def wide(df):
    hit = df.pivot_table(index="qid", columns="cond", values="hit", aggfunc="first")
    ctx = df.pivot_table(index="qid", columns="cond", values="ctx", aggfunc="first")
    sha = df.pivot_table(index="qid", columns="cond", values="sha", aggfunc="first")
    meta = df.drop_duplicates("qid").set_index("qid")[["n_real", "hard_flag"]]
    return hit, ctx, sha, meta


def contrast(hit, ctx, sha, a, b, mask=None, seed=42):
    if a not in hit or b not in hit:
        return {"n": 0, "mean": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "p": np.nan, "exposed": 0, "changed": 0}
    ok = hit[a].notna() & hit[b].notna()
    if mask is not None:
        ok &= mask
    d = (hit.loc[ok, a] - hit.loc[ok, b]).values.astype(float)
    exposed = int((ctx.loc[ok, a].fillna(False).astype(bool) & ~ctx.loc[ok, b].fillna(False).astype(bool)).sum() + (~ctx.loc[ok, a].fillna(False).astype(bool) & ctx.loc[ok, b].fillna(False).astype(bool)).sum())
    changed = int((sha.loc[ok, a] != sha.loc[ok, b]).sum())
    if len(d) == 0:
        return {"n": 0, "mean": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "p": np.nan, "exposed": exposed, "changed": changed}
    if not np.any(d != 0):
        return {"n": len(d), "mean": 0.0, "ci_lo": 0.0, "ci_hi": 0.0, "p": 1.0, "exposed": exposed, "changed": changed}
    m, lo, hi = paired_bootstrap(d, 10000, seed)
    return {"n": len(d), "mean": m, "ci_lo": lo, "ci_hi": hi, "p": float(sign_flip_p(d, 50000, seed)), "exposed": exposed, "changed": changed}


def analyze_ec(build_dir, name, responses, out_dir, min_exposed=MIN_EXPOSED, levels=LEVELS, kinds=KINDS, true_candidate=False):
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    df = load_ec(build_dir, name, responses)
    hit, ctx, sha, meta = wide(df)
    rows = []
    def add(label, a, b, primary=False, kind="", m=None, mask=None, stratum=""):
        rows.append({"contrast": label, "arm_a": a, "arm_b": b, "primary": primary, "kind": kind, "level": m, "stratum": stratum, **contrast(hit, ctx, sha, a, b, mask)})
    for m in levels:
        add("EC1 SF-RF", f"D{m}-SF", f"D{m}-RF", True, "D", m); add("EC2 SF-NF", f"D{m}-SF", f"D{m}-NF", True, "D", m)
    for kind in kinds:
        for m in levels:
            if kind == "U":
                add("U SF-RF", f"U{m}-SF", f"U{m}-RF", False, "U", m); add("U SF-NF", f"U{m}-SF", f"U{m}-NF", False, "U", m)
            add("OF-NF (oracle ceiling)", f"{kind}{m}-OF", f"{kind}{m}-NF", False, kind, m); add("SF-OF (gap to the oracle)", f"{kind}{m}-SF", f"{kind}{m}-OF", False, kind, m)
            add("damage NF(m)-NF(0)", f"{kind}{m}-NF", "M0-NF", False, kind, m)
    add("natural M0 SF-NF", "M0-SF", "M0-NF"); add("natural M0 SF-RF", "M0-SF", "M0-RF"); add("real candidates M0-NF - G1", "M0-NF", "G1")
    has_real = (meta["n_real"] > (1 if true_candidate else 0))
    for lab, mk in (("hard answer passes the shape", ~meta["hard_flag"].astype(bool)), ("hard answer would be flagged", meta["hard_flag"].astype(bool)), ("questions with real candidates", has_real)):
        for m in levels:
            add("EC1 SF-RF", f"D{m}-SF", f"D{m}-RF", False, "D", m, mask=mk, stratum=lab)
    R = pd.DataFrame(rows)
    R["testable"] = [bool(p and c >= min_exposed) if p else None for p, c in zip(R.primary, R.changed)]
    fam = R[R.primary & (R.testable == True)]                                                         # noqa: E712
    adj = holm({f"{r.contrast}|{r.level}": r.p for r in fam.itertuples()}) if len(fam) else {}
    R["p_holm"] = [adj.get(f"{r.contrast}|{r.level}", np.nan) if (r.primary and r.testable) else np.nan for r in R.itertuples()]
    R["supported"] = [bool(r.primary and r.testable and r.p_holm < 0.05 and (r.ci_lo > 0 or r.ci_hi < 0)) if r.primary else None for r in R.itertuples()]
    R.to_csv(out / "EC_RESULTS.csv", index=False)
    # break-even
    ec1 = R[(R.contrast == "EC1 SF-RF") & R.primary].sort_values("level")
    star = next((r for r in ec1.itertuples() if r.supported and r.mean > 0), None)
    rho = {}
    for m in levels:
        sub = df[df.cond == f"D{m}-NF"]
        rho[m] = round(float(sub.n_injected.sum() / max(sub.n_injected.sum() + sub.n_real.sum(), 1)), 3)
    rep = {"questions": int(len(hit)), "levels": {str(m): {"rho_observed": rho[m]} for m in levels},
           "rho_star": (f"level m={star.level}: rho = {rho[star.level]}" if star else f"not reached in the tested range (rho up to {max(rho.values())})"),
           "mean_hits": {c: round(float(hit[c].mean()), 4) for c in hit.columns}, "unknown_share": round(float(df.unknown.mean()), 4)}
    (out / "EC_SUMMARY.json").write_text(json.dumps(rep, indent=1))
    md = ["# E-C : résultats (analyse préenregistrée, appliquée mécaniquement)", "",
          "Un contraste est **soutenu** seulement si p de Holm < 0,05 **et** si l'intervalle bootstrap à 95 % exclut 0. Un contraste non soutenu **ne démontre pas** un effet nul. "
          f"Un contraste est **non testable** s'il a moins de {min_exposed} questions dont le prompt diffère entre les deux bras ; il est alors rapporté hors famille.", "",
          f"**Seuil de rentabilité ρ\\*** : {rep['rho_star']}.", "", "## Famille primaire (distracteurs détectables)", "", "| Contraste | Niveau m | ρ observé | n | Prompts modifiés | Écart | IC 95 % | p | p Holm | Testable | Soutenu |", "|---|---|---|---|---|---|---|---|---|---|---|"]
    for r in R[R.primary].itertuples():
        md.append(f"| {r.contrast} ({r.arm_a} − {r.arm_b}) | {r.level} | {rho[r.level]} | {r.n} | {r.changed} | {r.mean:+.4f} | [{r.ci_lo:+.4f} ; {r.ci_hi:+.4f}] | {r.p:.4f} | {'' if pd.isna(r.p_holm) else f'{r.p_holm:.4f}'} | {'oui' if r.testable else 'NON'} | {'**OUI**' if r.supported else 'non'} |")
    md += ["", "## Analyses secondaires (hors famille, non corrigées)", "", "| Analyse | Strate | Niveau | n | Prompts modifiés | Écart | IC 95 % | p brut |", "|---|---|---|---|---|---|---|---|"]
    for r in R[~R.primary].itertuples():
        lvl = "" if r.level is None or pd.isna(r.level) else int(r.level)
        md.append(f"| {r.kind} {r.contrast} | {r.stratum} | {lvl} | {r.n} | {r.changed} | {r.mean:+.4f} | [{r.ci_lo:+.4f} ; {r.ci_hi:+.4f}] | {r.p:.4f} |")
    md += ["", "## Hits@Hard moyen par condition", "", "```", hit.mean().round(4).to_string(), "```", "", "```", json.dumps(rep, indent=1), "```"]
    (out / "EC_REPORT.md").write_text("\n".join(md), encoding="utf-8")
    return R, rep
