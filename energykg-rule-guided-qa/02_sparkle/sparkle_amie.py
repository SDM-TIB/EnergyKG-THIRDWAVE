"""AMIE-SPaRKLE for the THIRDWAVE KG.

Applies AMIE rules to the KG following the SPaRKLE method (PCA heuristic):
a rule predicts head(a, b) from its body; a prediction that is not in the KG is kept
only if the entity on the functional side already has another value for the head
relation (otherwise the KG says nothing about it and the prediction is not judged).

Usage: choose STEP and edit the paths below, then run  python sparkle_amie.py  (or the Run button).

STEP = "predict"   -> predictions.tsv, rule_stats.tsv, groundings.jsonl, enriched_kg.tsv, enriched_kg.nt
STEP = "split"     -> train.tsv / test.tsv (mine AMIE on train.tsv for the evaluation)
STEP = "evaluate"  -> MRR and Hits@1/3/10 of predictions.tsv on test.tsv

KG files are AMIE input TSV: <subject>\t<predicate>\t<object>.
"""
from pathlib import Path
import os
from collections import defaultdict
import csv
import json
import random
import re

# ---------- EDIT YOUR SETTINGS HERE ----------
# Full paths: replace them with yours.
STEP = "predict"        # "predict", "split" or "evaluate"

import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import PIPELINE, DATA, RESULTS

# used by STEP = "predict"
default_rules = (RESULTS / "01_amie/selected/rules_selected.tsv" if PIPELINE == "A"
                 else RESULTS / "01_amie/run_20261202_104838_577247/rules_filtered.tsv")
RULES_FILE = os.environ.get("AMIE_RULES_FILE", str(default_rules))
KG_FILE = str(DATA / "energykg_clean.tsv")
OUTPUT_DIR = str(RESULTS / "02_sparkle/raw")

# used by STEP = "split"
SPLIT_DIR = str(RESULTS / "02_sparkle/eval_split")
TEST_RATIO = 0.2
SEED = 42

# used by STEP = "evaluate"
PREDICTIONS_FILE = str(RESULTS / "02_sparkle/raw/predictions.tsv")
TEST_FILE = str(RESULTS / "02_sparkle/eval_split/test.tsv")
# --------------------------------------------

NEQ = re.compile(r"(\S+)!=(\S+)")
MAX_GROUNDINGS = 3            # evidence paths kept per predicted fact (for CoT generation)
MAX_BINDINGS_PER_RULE = 500000


# ---------------------------------------------------------------- KG

class KG:
    def __init__(self, path):
        self.by_p = defaultdict(list)
        self.sp = defaultdict(lambda: defaultdict(set))
        self.po = defaultdict(lambda: defaultdict(set))
        self.triples = []
        seen = set()
        with open(path, encoding="utf-8") as handle:
            for line in handle:
                parts = line.rstrip("\n").split("\t")
                if len(parts) < 3:
                    continue
                t = tuple(x.strip() for x in parts[:3])
                if t in seen:
                    continue
                seen.add(t)
                s, p, o = t
                self.triples.append(t)
                self.by_p[p].append((s, o))
                self.sp[p][s].add(o)
                self.po[p][o].add(s)

    def has(self, s, p, o):
        return o in self.sp[p].get(s, ())


# ---------------------------------------------------------------- rules

def is_var(t):
    return t.startswith("?")


def local(t):
    return re.split(r"[#/]", t.strip("<>"))[-1]


class Rule:
    def __init__(self, rid, text, std, pca, fun_var):
        body, head = text.split("=>")
        self.neqs = NEQ.findall(body)
        bt = NEQ.sub(" ", body).split()
        self.body = [tuple(bt[i:i + 3]) for i in range(0, len(bt) - len(bt) % 3, 3)]
        self.head = tuple(head.split()[:3])
        self.id, self.text, self.std, self.pca = rid, text.strip(), std, pca
        fv = fun_var.strip()
        # AMIE writes -1/-2 (or ?a/?b): -1 = subject of the head, -2 = object
        self.functional = "object" if fv in ("-2", "?b") else "subject"


def read_rules(path):
    with open(path, encoding="utf-8") as handle:
        rows = [r for r in csv.reader(handle, delimiter="\t") if r]
    header = next((r for r in rows if any("Head Coverage" in c for c in r)), None)
    rules = [r for r in rows if "=>" in r[0]]
    if header is not None and len(header) == len(rules[0]) - 1:
        header = ["Rule"] + header
    names = [h.strip().lower() for h in header] if header else []

    def col(pred, default):
        return next((i for i, h in enumerate(names) if pred(h)), default)

    i_std = col(lambda h: ("std" in h or "standard" in h) and "conf" in h, 2)
    i_pca = col(lambda h: "pca" in h and "conf" in h, 3)
    i_fun = col(lambda h: "functional" in h, 7)
    return [Rule(f"r{n}", r[0], float(r[i_std]), float(r[i_pca]), r[i_fun])
            for n, r in enumerate(rules, 1)]


# ---------------------------------------------------------------- matching

def matches(atom, binding, kg):
    s, p, o = atom
    s, o = binding.get(s, s), binding.get(o, o)
    if not is_var(s) and not is_var(o):
        if kg.has(s, p, o):
            yield {}
    elif not is_var(s):
        for x in kg.sp[p].get(s, ()):
            yield {o: x}
    elif not is_var(o):
        for x in kg.po[p].get(o, ()):
            yield {s: x}
    else:
        for x, y in kg.by_p[p]:
            if s == o:
                if x == y:
                    yield {s: x}
            else:
                yield {s: x, o: y}


def order_atoms(atoms, kg):
    remaining, ordered, bound = list(atoms), [], set()
    while remaining:
        def cost(a):
            n_bound = sum(1 for t in (a[0], a[2]) if not is_var(t) or t in bound)
            return (-n_bound, len(kg.by_p[a[1]]))
        best = min(remaining, key=cost)
        ordered.append(best)
        remaining.remove(best)
        bound |= {t for t in (best[0], best[2]) if is_var(t)}
    return ordered


def body_bindings(rule, kg):
    ordered = order_atoms(rule.body, kg)
    stack, count = [(0, {})], 0
    while stack:
        i, b = stack.pop()
        if i == len(ordered):
            if any(b.get(x, x) == b.get(y, y) for x, y in rule.neqs):
                continue
            count += 1
            if count > MAX_BINDINGS_PER_RULE:
                print(f"  warning: {rule.id} stopped after {MAX_BINDINGS_PER_RULE} bindings")
                return
            yield b
            continue
        for ext in matches(ordered[i], b, kg):
            nb = dict(b)
            nb.update(ext)
            stack.append((i + 1, nb))


def ground(atom, b):
    return tuple(b.get(t, t) for t in atom)


# ---------------------------------------------------------------- predict

def pca_known(rule, kg, a, b):
    """True when the KG already gives another value on the functional side (SPaRKLE filter)."""
    p = rule.head[1]
    if rule.functional == "subject":
        return any(x != b for x in kg.sp[p].get(a, ()))
    return any(x != a for x in kg.po[p].get(b, ()))


def predict(rules_path, kg_path, out):
    out.mkdir(parents=True, exist_ok=True)
    kg = KG(kg_path)
    rules = read_rules(rules_path)
    print(f"KG: {len(kg.triples)} facts; rules: {len(rules)}", flush=True)

    facts = {}                     # (s, p, o) -> aggregated prediction
    groundings = defaultdict(list)
    stats = []
    for n, rule in enumerate(rules, 1):
        if n % 25 == 0:
            print(f"  {n}/{len(rules)} rules applied", flush=True)
        seen, known, new, unjudged = set(), 0, 0, 0
        for b in body_bindings(rule, kg):
            s, p, o = ground(rule.head, b)
            if is_var(s) or is_var(o):
                continue
            first = (s, p, o) not in seen
            seen.add((s, p, o))
            if kg.has(s, p, o):
                status = "known"
            elif pca_known(rule, kg, s, o):
                status = "predicted"
            else:
                status = "unjudged"
            if first:
                known += status == "known"
                new += status == "predicted"
                unjudged += status == "unjudged"
                key = (s, p, o)
                f = facts.setdefault(key, {"status": status, "rules": [], "std": 0.0, "pca": 0.0})
                f["rules"].append(rule.id)
                f["std"] = max(f["std"], rule.std)
                f["pca"] = max(f["pca"], rule.pca)
            key = (s, p, o, rule.id)
            if len(groundings[key]) < MAX_GROUNDINGS:
                groundings[key].append([ground(a, b) for a in rule.body])
        stats.append([rule.id, rule.text, rule.std, rule.pca, rule.functional, known, new, unjudged])

    # predictions.tsv: one line per fact entailed by at least one rule
    with (out / "predictions.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["subject", "predicate", "object", "status", "score_std", "score_pca", "n_rules", "rules"])
        for (s, p, o), v in sorted(facts.items(), key=lambda kv: (kv[0][1], -kv[1]["std"])):
            w.writerow([s, p, o, v["status"], round(v["std"], 6), round(v["pca"], 6),
                        len(v["rules"]), ",".join(v["rules"])])

    with (out / "rule_stats.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["rule_id", "rule", "std_conf", "pca_conf", "functional_side",
                    "known_facts", "new_predictions", "unjudged"])
        w.writerows(stats)

    # groundings.jsonl: evidence path of each entailed fact, input for CoT generation
    rule_by_id = {r.id: r for r in rules}
    with (out / "groundings.jsonl").open("w", encoding="utf-8") as f:
        for (s, p, o, rid), paths in groundings.items():
            status = facts[(s, p, o)]["status"]
            r = rule_by_id[rid]
            f.write(json.dumps({
                "head": [s, p, o], "status": status, "rule_id": rid, "rule": r.text,
                "std_conf": r.std, "pca_conf": r.pca, "body_facts": paths,
            }, ensure_ascii=False) + "\n")

    # enriched KG = KG + PCA-backed predictions
    added = [k for k, v in facts.items() if v["status"] == "predicted"]
    with (out / "enriched_kg.tsv").open("w", encoding="utf-8") as f:
        for s, p, o in kg.triples + added:
            f.write(f"{s}\t{p}\t{o}\n")
    with (out / "enriched_kg.nt").open("w", encoding="utf-8") as f:
        for s, p, o in kg.triples + added:
            if all(t.startswith("<") and t.endswith(">") for t in (s, p, o)):
                f.write(f"{s} {p} {o} .\n")

    count = defaultdict(int)
    for v in facts.values():
        count[v["status"]] += 1
    print(f"\nEntailed facts: {len(facts)}")
    print(f"  already in the KG (positives): {count['known']}")
    print(f"  new, PCA-backed (added to the enriched KG): {count['predicted']}")
    print(f"  new, not judged (no known value on the functional side, not added): {count['unjudged']}")
    print(f"Enriched KG: {len(kg.triples)} + {len(added)} = {len(kg.triples) + len(added)} facts")
    print(f"Files written to {out}")


# ---------------------------------------------------------------- split / evaluate

def split(kg_path, out, test_ratio, seed):
    out.mkdir(parents=True, exist_ok=True)
    kg = KG(kg_path)
    triples = list(kg.triples)
    random.Random(seed).shuffle(triples)
    n_test = int(len(triples) * test_ratio)
    test, train = triples[:n_test], triples[n_test:]
    # keep every test entity and relation visible in train
    ents = {x for s, _, o in train for x in (s, o)}
    rels = {p for _, p, _ in train}
    moved = [t for t in test if t[0] not in ents or t[2] not in ents or t[1] not in rels]
    test = [t for t in test if t not in set(moved)]
    train += moved
    for name, data in (("train.tsv", train), ("test.tsv", test)):
        with (out / name).open("w", encoding="utf-8") as f:
            for t in data:
                f.write("\t".join(t) + "\n")
    print(f"train: {len(train)} facts, test: {len(test)} facts ({len(moved)} moved to train) -> {out}")


def evaluate(pred_path, test_path):
    cand = defaultdict(list)
    with open(pred_path, encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            if row["status"] == "known":
                continue
            cand[(row["subject"], row["predicate"])].append((float(row["score_std"]), row["object"]))
    for k in cand:
        cand[k].sort(key=lambda x: -x[0])
    ranks, per_rel = [], defaultdict(list)
    with open(test_path, encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            s, p, o = parts[:3]
            objs = [x for _, x in cand.get((s, p), [])]
            rank = objs.index(o) + 1 if o in objs else None
            ranks.append(rank)
            per_rel[p].append(rank)

    def report(rs):
        n = len(rs)
        mrr = sum(1 / r for r in rs if r) / n
        hits = {k: sum(1 for r in rs if r and r <= k) / n for k in (1, 3, 10)}
        return n, mrr, hits

    n, mrr, hits = report(ranks)
    print(f"Test facts: {n} | MRR {mrr:.4f} | Hits@1 {hits[1]:.4f} | Hits@3 {hits[3]:.4f} | Hits@10 {hits[10]:.4f}")
    print("(test facts with no prediction count as misses)\n")
    print("Per relation (relations with at least one hit):")
    for p, rs in sorted(per_rel.items(), key=lambda kv: -len(kv[1])):
        n, mrr, hits = report(rs)
        if hits[10] > 0:
            print(f"  {local(p):35s} n={n:5d}  MRR {mrr:.3f}  Hits@10 {hits[10]:.3f}")


def main():
    if STEP == "split":
        split(KG_FILE, Path(SPLIT_DIR), TEST_RATIO, SEED)
    elif STEP == "predict":
        for path in (RULES_FILE, KG_FILE):
            if not Path(path).is_file():
                raise SystemExit(f"Missing file: {path}  (edit the settings at the top of sparkle_amie.py)")
        predict(RULES_FILE, KG_FILE, Path(OUTPUT_DIR))
    elif STEP == "evaluate":
        evaluate(PREDICTIONS_FILE, TEST_FILE)
    else:
        raise SystemExit('STEP must be "predict", "split" or "evaluate"')


if __name__ == "__main__":
    main()
