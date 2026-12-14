"""PRE-REGISTERED analysis of the v24 campaign (protocol Protocole_RAG_controle_v24.md, sections 9 and 10, and Protocole_v24_declare_avant_execution.md).  Applied MECHANICALLY: nothing here depends on the results.

Unit of analysis: the QUESTION (one model, so no model cluster).  Metric: Hits@Hard = the expected answer is among the comma-separated answers (v20 normalisation: lower case, punctuation removed, articles removed).
PRIMARY FAMILY (per KG, family-wise Holm over the TESTABLE contrasts, alpha = 0.05, two-sided sign-flip test of the paired per-question differences):
    C1  N1m - G1m   on BRINK questions (ORIG + EXT), ENTITY-answer questions
    C2  N1m - PSm   on BRINK questions with a PS arm (the question has candidates), ENTITY-answer questions     (the contrast of the exact object, at constant relevance to the subject)
    C3  N1m - G1m   on RND (random held-out facts), ENTITY-answer questions
A contrast is TESTABLE only if at least MIN_EXPOSED questions have a DIFFERENTIAL EXPOSURE (the answer is in the N1 prompt and not in the G1 prompt).  A non-testable contrast is REPORTED and is NOT in the family.
DECISION RULE: SUPPORTED iff Holm-adjusted p < 0.05 AND the 95% bootstrap interval excludes 0.  Otherwise NOT SUPPORTED, which does NOT prove the effect is zero.
SECONDARY (reported, never in the family): N1m-PLm, PSm-PLm, G1v/N1v (visible names), N1m-N1v, per set (ORIG / EXT), per exposure stratum, VALUE-answer questions apart.
"""
from __future__ import annotations

import json
import re
import string
from pathlib import Path

import numpy as np
import pandas as pd

from .stats import holm, paired_bootstrap, sign_flip_p

MIN_EXPOSED = 20
ARTICLES = {"a", "an", "the"}


def norm(t, loose=False):
    t = "".join(c for c in str(t).lower().replace("\u2014", " ") if c not in string.punctuation)
    t = " ".join(w for w in t.split() if w not in ARTICLES)
    return t.replace(" ", "") if loose else t


def parse(raw, loose=False):
    return {n for n in (norm(p, loose) for p in re.split(r"[,\n\r]+", str(raw or "").strip())) if n}


def load(build_dir, kgs, responses):
    resp = {}
    for line in open(responses, encoding="utf-8"):
        try:
            r = json.loads(line); resp[r["sha"]] = r
        except Exception:
            pass
    rows = []
    for kg in kgs:
        for line in open(Path(build_dir) / f"prompt_index_{kg}.jsonl", encoding="utf-8"):
            r = json.loads(line); a = resp.get(r["sha"])
            if a is None:
                continue
            txt = a["response"]
            rows.append({**{k: r[k] for k in ("kg", "qid", "set", "batch", "cond", "hard_is_value", "answer_in_ctx", "n_inferred_shown", "placebo_PL", "placebo_PS", "question_source")},
                         "response": txt, "hit": int(norm(r["hard"]) in parse(txt)), "hit_loose": int(norm(r["hard"], True) in parse(txt, True)), "is_empty": int(not str(txt).strip()),
                         "is_unknown": int(str(txt).strip().upper().startswith("UNKNOWN")), "out_tokens": a.get("out_tokens", 0), "batch_seconds": a.get("batch_seconds", 0), "batch_size": a.get("batch_size", 1)})
    return pd.DataFrame(rows)


def wide(df, col="hit"):
    w = df.pivot_table(index=["kg", "qid"], columns="cond", values=col, aggfunc="first")
    meta = df.drop_duplicates(["kg", "qid"]).set_index(["kg", "qid"])[["set", "batch", "hard_is_value", "n_inferred_shown", "placebo_PL", "placebo_PS"]]
    ctx = df.pivot_table(index=["kg", "qid"], columns="cond", values="answer_in_ctx", aggfunc="first")
    ctx.columns = [f"ctx_{c}" for c in ctx.columns]
    return w.join(meta).join(ctx)


def contrast(w, a, b, mask, seed=42):
    S = w[mask & w[a].notna() & w[b].notna()]
    d = (S[a] - S[b]).values.astype(float)
    exposed = int(((S.get(f"ctx_{a}", 0).fillna(False).astype(bool)) & ~(S.get(f"ctx_{b}", 0).fillna(False).astype(bool))).sum()) if f"ctx_{a}" in S and f"ctx_{b}" in S else None
    if len(d) == 0:
        return {"n": 0, "mean": np.nan, "ci_lo": np.nan, "ci_hi": np.nan, "p": np.nan, "differential_exposure": exposed}
    if not np.any(d != 0):
        return {"n": len(d), "mean": 0.0, "ci_lo": 0.0, "ci_hi": 0.0, "p": 1.0, "differential_exposure": exposed}
    m, lo, hi = paired_bootstrap(d, 10000, seed)
    return {"n": len(d), "mean": float(m), "ci_lo": float(lo), "ci_hi": float(hi), "p": float(sign_flip_p(d, 50000, seed)), "differential_exposure": exposed}


def analyze(build_dir, kgs, responses, out_dir, min_exposed=MIN_EXPOSED):
    df = load(build_dir, kgs, responses); out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    W = wide(df); rows = []
    ent = ~W["hard_is_value"].astype(bool)
    for kg in kgs:
        k = W.index.get_level_values("kg") == kg
        brink = k & W["set"].isin(["ORIG", "EXT"]).values & ent.values; rnd = k & (W["set"] == "RND").values & ent.values
        specs = [("C1", "N1m", "G1m", brink, True), ("C2", "N1m", "PSm", brink & (W["placebo_PS"] == "ok").values, True), ("C3", "N1m", "G1m", rnd, True)]
        for name, a, b, mask, primary in specs:
            # exposure is defined against G1m even for C2 (the answer is in N1 but not in the declared-only prompt)
            r = contrast(W, a, b, pd.Series(mask, index=W.index)); S = W[pd.Series(mask, index=W.index) & W[a].notna() & W[b].notna()]
            r["differential_exposure"] = int((S["ctx_N1m"].fillna(False).astype(bool) & ~S["ctx_G1m"].fillna(False).astype(bool)).sum()) if "ctx_N1m" in S and "ctx_G1m" in S else None
            rows.append({"kg": kg, "contrast": name, "arm_a": a, "arm_b": b, "primary": primary, **r, "testable": bool((r["differential_exposure"] or 0) >= min_exposed and r["n"] > 0)})
        sec = [("N1m-PLm", "N1m", "PLm", brink & (W["placebo_PL"] == "ok").values), ("PSm-PLm", "PSm", "PLm", brink & (W["placebo_PL"] == "ok").values & (W["placebo_PS"] == "ok").values),
               ("G1v vs G1m", "G1v", "G1m", brink | rnd), ("N1v-G1v", "N1v", "G1v", brink | rnd), ("N1m-N1v", "N1m", "N1v", brink | rnd),
               ("C1 on ORIG only", "N1m", "G1m", k & (W["set"] == "ORIG").values & ent.values), ("C1 on EXT only", "N1m", "G1m", k & (W["set"] == "EXT").values & ent.values),
               ("VALUE answers: N1m-G1m", "N1m", "G1m", k & W["hard_is_value"].astype(bool).values)]
        for name, a, b, mask in sec:
            rows.append({"kg": kg, "contrast": name, "arm_a": a, "arm_b": b, "primary": False, **contrast(W, a, b, pd.Series(mask, index=W.index)), "testable": None})
        for lab, sub in (("answer in the N1 prompt", W["ctx_N1m"].fillna(False).astype(bool)), ("answer NOT in the N1 prompt", ~W["ctx_N1m"].fillna(False).astype(bool))):
            m = k & (brink | rnd) & sub.values
            rows.append({"kg": kg, "contrast": f"N1m-G1m, stratum: {lab}", "arm_a": "N1m", "arm_b": "G1m", "primary": False, **contrast(W, "N1m", "G1m", pd.Series(m, index=W.index)), "testable": None})
    R = pd.DataFrame(rows)
    fam = R[R.primary & R.testable]
    adj = holm({f"{r.kg}|{r.contrast}": r.p for r in fam.itertuples()}) if len(fam) else {}
    R["p_holm"] = [adj.get(f"{r.kg}|{r.contrast}", np.nan) if (r.primary and r.testable) else np.nan for r in R.itertuples()]
    R["supported"] = [bool(r.primary and r.testable and r.p_holm < 0.05 and (r.ci_lo > 0 or r.ci_hi < 0)) if r.primary else None for r in R.itertuples()]
    R.to_csv(out / "V24_RESULTS.csv", index=False)
    # data quality
    dq = {"answers": int(len(df)), "empty_share": round(float(df["is_empty"].mean()), 4) if len(df) else None, "unknown_share": round(float(df["is_unknown"].mean()), 4) if len(df) else None,
          "mean_out_tokens": round(float(df.out_tokens.mean()), 2) if len(df) else None, "hits_strict": round(float(df.hit.mean()), 4) if len(df) else None, "hits_loose": round(float(df.hit_loose.mean()), 4) if len(df) else None}
    cov = {kg: {"questions_with_G1m_and_N1m": int(W.loc[kg][["G1m", "N1m"]].dropna().shape[0]) if kg in W.index.get_level_values(0) else 0} for kg in kgs}
    by_cond = df.groupby(["kg", "cond"]).hit.mean().unstack().round(4)
    (out / "V24_DATA_QUALITY.json").write_text(json.dumps({"data_quality": dq, "coverage": cov}, indent=1))
    md = ["# Campagne v24 : résultats (analyse préenregistrée, appliquée mécaniquement)", "",
          "## Règle de décision", "Un contraste est **soutenu** seulement si p ajusté de Holm < 0,05 **et** si l'intervalle bootstrap à 95 % exclut 0. Un contraste **non testable** (moins de "
          f"{min_exposed} questions à exposition différentielle) est rapporté mais **hors famille**. Un contraste non soutenu **ne démontre pas** un effet nul.", "",
          "## Famille primaire", "", "| KG | Contraste | n | Exposition différentielle | Écart | IC 95 % | p | p Holm | Testable | Soutenu |", "|---|---|---|---|---|---|---|---|---|---|"]
    for r in R[R.primary].itertuples():
        md.append(f"| {r.kg} | {r.contrast} ({r.arm_a} − {r.arm_b}) | {r.n} | {r.differential_exposure} | {r.mean:+.4f} | [{r.ci_lo:+.4f} ; {r.ci_hi:+.4f}] | {r.p:.4f} | {'' if pd.isna(r.p_holm) else f'{r.p_holm:.4f}'} | {'oui' if r.testable else 'NON'} | {'**OUI**' if r.supported else 'non'} |")
    md += ["", "## Contrôles et analyses secondaires (hors famille)", "", "| KG | Analyse | n | Écart | IC 95 % | p brut |", "|---|---|---|---|---|---|"]
    for r in R[~R.primary].itertuples():
        md.append(f"| {r.kg} | {r.contrast} | {r.n} | {r.mean:+.4f} | [{r.ci_lo:+.4f} ; {r.ci_hi:+.4f}] | {r.p:.4f} |")
    md += ["", "## Hits@Hard moyen par condition", "", "```\n" + by_cond.to_string() + "\n```", "", "## Qualité des données", "", "```", json.dumps({"data_quality": dq, "coverage": cov}, indent=1), "```"]
    (out / "V24_REPORT.md").write_text("\n".join(md), encoding="utf-8")
    return R
