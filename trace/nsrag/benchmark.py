"""Question construction of the v20 campaign ("BRINK-style"), reproduced, and its BRINK-LIKE extension (gate G-c).

WHAT THE CAMPAIGN DOES (read in src/Symbolic_Learning/benchmark_construction.py and question_generation.py):
  1. POOL of removable facts = the groundings whose HEAD is in the complete graph and is NOT a body atom of any grounding, de-duplicated by head, sorted by (PCA descending, rule id, head).
  2. SPLIT 8:1:1 (BRINK proportions) with a TEST FLOOR of 100 questions, shuffled with seed 42 (pandas), then train | validation | test.
  3. The removed facts are the TEST heads only.   4. Question text: an LLM (validated: the subject must be in the question, the answer must not) with a deterministic template as fallback.

WHAT IS CALLED HERE ...
  "BRINK-original (v20)" : the questions produced by the campaign code above.  Their relation to the official BRINK release is NOT verified here.
  "BRINK-like (nsrag extension)" : the SAME pool, the SAME order and the SAME seed, taking additional questions from the facts the campaign did not use (train and validation rows).  Never an official BRINK benchmark.
Extension questions are evaluated in separate BATCHES, each with its own incomplete graph (only the batch's heads removed), exactly as the original questions are.
"""
from __future__ import annotations

import ast
import hashlib

import pandas as pd

from .evidence import canonical_fact
from .kg import local_name

SPLIT_SEED, SPLIT_RATIOS, TEST_FLOOR = 42, (0.8, 0.1, 0.1), 100

GENERIC_RELATION_TEMPLATES = ["What is the {relation} of {s}?", "Which entity is related to {s} by {relation}?"]
REL_TEMPLATES_BY_DATASET = {"FrenchRoyalty": {"parent": ["What is the parent of {s}?", "Which person is a parent of {s}?"], "mother": ["Who is the mother of {s}?"], "father": ["Who is the father of {s}?"],
                                              "spouse": ["Who is the spouse of {s}?"], "hasSpouse": ["Who is the spouse of {s}?"], "child": ["Who is a child of {s}?"], "successor": ["Who is the successor of {s}?"],
                                              "predecessor": ["Who is the predecessor of {s}?"], "gender": ["What is the gender of {s}?"], "name": ["What is the name associated with {s}?"]}}


def fact_id(fact) -> str:
    return hashlib.sha1(repr(tuple(fact)).encode("utf-8")).hexdigest()[:16]


def normalize_for_entity_match(x: str) -> str:
    return x.replace("_", " ").lower()


def make_question_template(name: str, fact) -> str:
    s, r, o = map(local_name, fact)
    templates = REL_TEMPLATES_BY_DATASET.get(name, {}).get(r)
    if not templates:
        templates = [x.format(relation=r.replace("_", " "), s=s) for x in GENERIC_RELATION_TEMPLATES]
    for t in templates:
        q = t.format(s=s, relation=r.replace("_", " "))
        if normalize_for_entity_match(o) not in normalize_for_entity_match(q):
            return q
    return templates[0].format(s=s, relation=r.replace("_", " "))


def _frame(rows) -> pd.DataFrame:
    df = pd.DataFrame(rows)
    df["head_canon"] = df["head"].map(canonical_fact)
    df["body_canon"] = df["body"].map(lambda x: [canonical_fact(a) for a in (ast.literal_eval(x) if isinstance(x, str) else x)])
    return df


def eligible_pool(groundings: list[dict], complete_facts: set) -> pd.DataFrame:
    g2 = _frame([{"rule_id": g["rule_id"], "rule_text": g["rule_text"], "pca_confidence": g["pca_confidence"], "body": g["body"], "head": g["head"]} for g in groundings])
    body_atoms = {a for body in g2["body_canon"] for a in body}
    return (g2[g2["head_canon"].isin(complete_facts) & ~g2["head_canon"].isin(body_atoms)].sort_values(["pca_confidence", "rule_id", "head_canon"], ascending=[False, True, True], kind="stable")
            .drop_duplicates("head_canon").reset_index(drop=True))


def split_pool(pool: pd.DataFrame, ratios=SPLIT_RATIOS, floor: int = TEST_FLOOR, seed: int = SPLIT_SEED) -> dict:
    n = len(pool); tf, vf, sf = ratios; natural = int(round(n * sf))
    if n <= floor:
        train_n = val_n = 0; test_n = n; policy = f"all_available_as_test_pool_leq_floor_{floor}"
    elif natural >= floor:
        train_n = int(round(n * tf)); val_n = n - train_n - natural; test_n = natural; policy = "brink_proportional_80_10_10_of_full_grounding_pool"
    else:
        test_n = floor; rem = n - test_n; val_n = int(round(rem * (vf / (tf + vf)))); train_n = rem - val_n; policy = f"brink_811_with_test_floor_{floor}_train_val_share_remainder_8to1"
    sh = pool.sample(frac=1.0, random_state=seed).reset_index(drop=True)
    return {"train": sh.iloc[:train_n].copy(), "validation": sh.iloc[train_n:train_n + val_n].copy(), "test": sh.iloc[train_n + val_n:train_n + val_n + test_n].copy(), "policy": policy, "shuffled": sh}


def pool_from_split_files(train: pd.DataFrame, val: pd.DataFrame, test: pd.DataFrame) -> pd.DataFrame:
    """The pool is the union of the three split files (their rows ARE the pool rows); used when the complete graph is not at hand."""
    allr = pd.concat([train, val, test], ignore_index=True)
    allr["head_canon"] = allr["head_canon"].map(lambda x: tuple(ast.literal_eval(x)) if isinstance(x, str) else tuple(x))
    return allr.sort_values(["pca_confidence", "rule_id", "head_canon"], ascending=[False, True, True], kind="stable").drop_duplicates("head_canon").reset_index(drop=True)


def question_row(name: str, pos: int, row, complete_idx: dict, origin: str, batch: int) -> dict:
    s, r, o = map(local_name, row["head_canon"])
    q = make_question_template(name, (s, r, o))
    return {"question_id": f"{name}_{origin}_{pos:06d}", "fact_id": fact_id((s, r, o)), "question": q, "question_source": "template", "topic_entity": s, "relation": r, "hard_answer": o,
            "gold_answers": sorted(complete_idx.get((s, r), {o})), "head": [s, r, o], "rule_id": str(row["rule_id"]), "pca_confidence": float(row["pca_confidence"]), "origin": origin, "batch": batch}


def extension(name: str, split: dict, complete_idx: dict, n_extra: int, value_relations=frozenset(), batch_size: int = 100) -> list[dict]:
    """BRINK-like questions: the facts the campaign did NOT use (train and validation rows, in their shuffled order), without relations whose answers are VALUES (female, Yes...),
    in batches of `batch_size` heads removed together (the original questions are batch 0)."""
    test_heads = set(split["test"]["head_canon"])
    rows = [r for _, r in split["shuffled"].iterrows() if r["head_canon"] not in test_heads and local_name(r["head_canon"][1]) not in value_relations]
    out = []
    for i, r in enumerate(rows[:n_extra]):
        out.append(question_row(name, i, r, complete_idx, "EXT", 1 + i // batch_size))
    return out
