"""BRINK-compatible answer parsing and metrics (set-based; NOT the permissive substring accuracy of DIGIMON's evaluator)."""
from __future__ import annotations

import re
import string

ARTICLES = {"a", "an", "the"}


def normalize_answer(text) -> str:
    text = str(text).lower().replace("\u2014", " ")
    text = "".join(ch for ch in text if ch not in string.punctuation)
    return " ".join(tok for tok in text.split() if tok not in ARTICLES)


def process_prediction(raw, split_on_spaces: bool = False, strip_pad: bool = False) -> set:
    """Split a raw answer into a set of normalised answers.

    split_on_spaces   also split on spaces and tabs (the evaluator of the v20 pipeline, written to be BRINK-compatible, has this switch).
    strip_pad         drop the `<pad>` token.  [?] Whether the BRINK evaluator does this could not be verified from public sources: keep it off
                      unless the BRINK code confirms it, and report which mode was used."""
    if raw is None:
        return set()
    text = str(raw).strip()
    if strip_pad:
        text = text.replace("<pad>", " ")
    out = set()
    for part in re.split(r"[,\n\r\t ]+" if split_on_spaces else r"[,\n\r]+", text):
        n = normalize_answer(part)
        if n:
            out.add(n)
    return out


def example_metrics(pred: set, gold: set, hard: str) -> dict:
    ov = pred & gold
    return {"hits_any": float(bool(ov)), "precision": len(ov) / len(pred) if pred else 0.0, "recall": len(ov) / len(gold) if gold else 0.0,
            "f1": (2.0 * len(ov) / (len(pred) + len(gold))) if (len(pred) + len(gold)) else 0.0, "hits_hard": float(normalize_answer(hard) in pred)}


def aggregate(rows, split_on_spaces: bool = False, strip_pad: bool = False) -> dict:
    """rows: iterable of (raw_prediction, gold_answers, hard_answer). `abstention` = share of empty / UNKNOWN predictions."""
    rows = list(rows)
    pp = lambda p: process_prediction(p, split_on_spaces, strip_pad)
    vals = [example_metrics(pp(p), {normalize_answer(x) for x in g if normalize_answer(x)}, h) for p, g, h in rows]
    if not vals:
        return {"n": 0}
    n = len(vals)
    ha, hh = sum(v["hits_any"] for v in vals) / n, sum(v["hits_hard"] for v in vals) / n
    return {"n": n, "hits_any": ha, "hits_hard": hh, "hhr": hh / ha if ha > 0 else float("nan"), "precision": sum(v["precision"] for v in vals) / n,
            "recall": sum(v["recall"] for v in vals) / n, "f1": sum(v["f1"] for v in vals) / n,
            "abstention": sum(1 for p, _, _ in rows if not (pp(p) - {"unknown"})) / n}
