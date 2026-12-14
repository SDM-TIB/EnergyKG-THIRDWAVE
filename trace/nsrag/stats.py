"""Paired inference for the declared contrasts: bootstrap CI, sign-flip permutation test, Holm correction.

Every contrast is a paired per-question difference d_i = score_i(A) - score_i(B) (reciprocal rank for Level S, per-question hit for the RAG level).
"""
from __future__ import annotations

import numpy as np
import pandas as pd


def paired_bootstrap(d, boot: int = 10000, seed: int = 42):
    """(mean, lo, hi): percentile 95 % interval of the mean paired difference."""
    d = np.asarray(d, float)
    if len(d) == 0:
        return float("nan"), float("nan"), float("nan")
    m = d[np.random.default_rng(seed).integers(0, len(d), size=(boot, len(d)))].mean(1)
    return float(d.mean()), float(np.percentile(m, 2.5)), float(np.percentile(m, 97.5))


def sign_flip_p(d, n_perm: int = 20000, seed: int = 42) -> float:
    """Two-sided paired permutation (sign-flip) test of H0: the mean paired difference is 0.  Exact for n <= 16, Monte Carlo (with the +1 correction) above."""
    d = np.asarray(d, float)
    d = d[d != 0]                                   # zero differences carry no information about the sign
    n = len(d)
    if n == 0:
        return 1.0
    obs = abs(d.sum())
    if n <= 16:
        signs = ((np.arange(2 ** n)[:, None] >> np.arange(n)) & 1) * 2 - 1
        return float((np.abs(signs @ d) >= obs - 1e-12).mean())
    rng = np.random.default_rng(seed)
    s = rng.choice([-1.0, 1.0], size=(n_perm, n)) @ d
    return float((1 + (np.abs(s) >= obs - 1e-12).sum()) / (n_perm + 1))


def holm(pvals: dict) -> dict:
    """Holm-Bonferroni adjusted p-values (monotone), keyed like the input."""
    items = sorted(pvals.items(), key=lambda kv: kv[1])
    m, out, running = len(items), {}, 0.0
    for i, (k, p) in enumerate(items):
        running = max(running, min(1.0, (m - i) * p))
        out[k] = running
    return out


def contrast_table(scores: dict, contrasts, boot: int = 10000, seed: int = 42) -> pd.DataFrame:
    """scores: {condition: per-question array}; contrasts: [(name, A, B)] meaning A - B.  Returns mean, CI, raw p, Holm p over ALL listed contrasts,
    and, when no question is discordant, the 'rule of three' upper bound 3/n (a null interval is not an equivalence)."""
    rows = []
    for name, a, b in contrasts:
        d = np.asarray(scores[a], float) - np.asarray(scores[b], float)
        m, lo, hi = paired_bootstrap(d, boot, seed)
        disc = int((d != 0).sum())
        rows.append({"contrast": name, "n": len(d), "mean_diff": m, "ci_lo": lo, "ci_hi": hi, "discordant_questions": disc, "p_raw": sign_flip_p(d, seed=seed),
                     "zero_discordance_upper_bound": (3.0 / len(d)) if disc == 0 and len(d) else float("nan")})
    T = pd.DataFrame(rows)
    adj = holm(dict(zip(T["contrast"], T["p_raw"])))
    T["p_holm"] = T["contrast"].map(adj)
    return T
