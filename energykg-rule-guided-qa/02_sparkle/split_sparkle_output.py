"""Split the SPaRKLE output into additions (multi-valued relations) and negatives (single-valued relations).

Reads the output of sparkle_amie.py (it does not modify it) and writes a new folder.

Why: SPaRKLE only predicts a fact when the entity already has another value for that relation
(PCA assumption). On a relation that allows several values (measuresVariable, hasInputVariable, ...)
such a prediction is a plausible ADDITION. On a relation that allows one value per entity
(locatedInCountry, hasTemporalResolution, ...) it CONTRADICTS the existing value, so it is a
NEGATIVE (MetaMine's heuristic negative edge) and must not be added to the KG.

A relation side counts as single-valued when its entities have on average at most
SINGLE_VALUE_THRESHOLD values in the KG. The side is the one AMIE used for the PCA
(functional variable of the rule).

Outputs (in OUTPUT_DIR):
  relation_cardinality.tsv       average number of values per entity, for every relation and side
  additions.tsv                  predictions on multi-valued relations (kept)
  negatives.tsv                  predictions on single-valued relations, with the value already in the KG
  enriched_kg.tsv / .nt          KG + additions only
  groundings_positive.jsonl      evidence of facts already in the KG        (POSITIVE CoTs)
  groundings_addition.jsonl      evidence of the additions                  (plausible new facts)
  groundings_negative.jsonl      evidence of the contradictions             (NEGATIVE CoTs)
  summary.txt                    counts
"""
from pathlib import Path
from collections import defaultdict
import csv
import json
import re

# ---------- EDIT YOUR SETTINGS HERE ----------
# Full paths: replace them with yours.
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from config import DATA, RESULTS

KG_FILE = str(DATA / "energykg_clean.tsv")
SPARKLE_DIR = str(RESULTS / "02_sparkle/raw")
OUTPUT_DIR = str(RESULTS / "02_sparkle/classified")

SINGLE_VALUE_THRESHOLD = 1.1   # at most 1.1 values per entity on average -> single-valued
# --------------------------------------------


def local(t):
    return re.split(r"[#/]", t.strip("<>"))[-1]


def main():
    sparkle = Path(SPARKLE_DIR)
    out = Path(OUTPUT_DIR)
    for path in (Path(KG_FILE), sparkle / "predictions.tsv", sparkle / "rule_stats.tsv", sparkle / "groundings.jsonl"):
        if not path.is_file():
            raise SystemExit(f"Missing file: {path}  (edit the settings at the top of this script)")
    if out.resolve() == sparkle.resolve():
        raise SystemExit("OUTPUT_DIR must be different from SPARKLE_DIR")
    out.mkdir(parents=True, exist_ok=True)

    # KG and cardinalities
    print("Loading KG ...", flush=True)
    triples, seen = [], set()
    sp = defaultdict(lambda: defaultdict(set))
    po = defaultdict(lambda: defaultdict(set))
    with open(KG_FILE, encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            t = tuple(x.strip() for x in parts[:3])
            if t in seen:
                continue
            seen.add(t)
            triples.append(t)
            s, p, o = t
            sp[p][s].add(o)
            po[p][o].add(s)

    def avg(index, p):
        groups = index[p]
        return sum(len(v) for v in groups.values()) / len(groups) if groups else 0.0

    card = {(p, "subject"): avg(sp, p) for p in sp}
    card.update({(p, "object"): avg(po, p) for p in po})

    with (out / "relation_cardinality.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.writer(f, delimiter="\t")
        w.writerow(["relation", "avg_objects_per_subject", "avg_subjects_per_object"])
        for p in sorted(sp, key=local):
            w.writerow([local(p), round(card[(p, "subject")], 3), round(card[(p, "object")], 3)])

    # side used by each rule for the PCA
    side = {}
    with (sparkle / "rule_stats.tsv").open(encoding="utf-8") as handle:
        for row in csv.DictReader(handle, delimiter="\t"):
            side[row["rule_id"]] = row["functional_side"]

    def single_valued(p, rule_ids):
        """Single-valued when every rule that produced the fact uses a single-valued side."""
        return all(card.get((p, side.get(r, "subject")), 0) <= SINGLE_VALUE_THRESHOLD for r in rule_ids)

    # classify predictions
    category = {}                       # (s, p, o) -> positive / addition / negative / unjudged
    additions, negatives = [], []
    with (sparkle / "predictions.tsv").open(encoding="utf-8") as handle:
        reader = csv.DictReader(handle, delimiter="\t")
        cols = reader.fieldnames
        for row in reader:
            key = (row["subject"], row["predicate"], row["object"])
            if row["status"] == "known":
                category[key] = "positive"
            elif row["status"] == "unjudged":
                category[key] = "unjudged"
            else:
                rule_ids = row["rules"].split(",")
                s, p, o = key
                if single_valued(p, rule_ids):
                    category[key] = "negative"
                    first = side.get(rule_ids[0], "subject")
                    existing = sp[p][s] if first == "subject" else po[p][o]
                    negatives.append(row | {"value_in_kg": " | ".join(sorted(existing))})
                else:
                    category[key] = "addition"
                    additions.append(row)

    with (out / "additions.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols, delimiter="\t")
        w.writeheader()
        w.writerows(additions)
    with (out / "negatives.tsv").open("w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=cols + ["value_in_kg"], delimiter="\t")
        w.writeheader()
        w.writerows(negatives)

    # enriched KG = KG + additions only
    added = [(r["subject"], r["predicate"], r["object"]) for r in additions]
    with (out / "enriched_kg.tsv").open("w", encoding="utf-8") as f:
        for s, p, o in triples + added:
            f.write(f"{s}\t{p}\t{o}\n")
    with (out / "enriched_kg.nt").open("w", encoding="utf-8") as f:
        for s, p, o in triples + added:
            if all(t.startswith("<") and t.endswith(">") for t in (s, p, o)):
                f.write(f"{s} {p} {o} .\n")

    # split groundings for the CoTs
    files = {name: (out / f"groundings_{name}.jsonl").open("w", encoding="utf-8")
             for name in ("positive", "addition", "negative")}
    counts = defaultdict(int)
    with (sparkle / "groundings.jsonl").open(encoding="utf-8") as handle:
        for line in handle:
            g = json.loads(line)
            cat = category.get(tuple(g["head"]))
            if cat in files:
                g["label"] = {"positive": "POSITIVE", "addition": "PLAUSIBLE", "negative": "NEGATIVE"}[cat]
                files[cat].write(json.dumps(g, ensure_ascii=False) + "\n")
                counts[cat] += 1
    for f in files.values():
        f.close()

    n_cat = defaultdict(int)
    for c in category.values():
        n_cat[c] += 1
    by_rel = defaultdict(lambda: [0, 0])
    for r in additions:
        by_rel[local(r["predicate"])][0] += 1
    for r in negatives:
        by_rel[local(r["predicate"])][1] += 1

    lines = [
        f"Facts entailed by the rules: {len(category)}",
        f"  positives (already in the KG): {n_cat['positive']}",
        f"  additions (multi-valued relations, added to the enriched KG): {n_cat['addition']}",
        f"  negatives (single-valued relations, contradict the KG, not added): {n_cat['negative']}",
        f"  unjudged (no value known, not added): {n_cat['unjudged']}",
        f"Enriched KG: {len(triples)} + {len(added)} = {len(triples) + len(added)} facts",
        f"Groundings written: positive {counts['positive']}, addition {counts['addition']}, negative {counts['negative']}",
        "",
        "Per relation (additions / negatives):",
    ]
    for rel, (a, n) in sorted(by_rel.items(), key=lambda kv: -sum(kv[1])):
        lines.append(f"  {rel:35s} {a:4d} / {n:4d}")
    text = "\n".join(lines)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)
    print(f"\nFiles written to {out}")


if __name__ == "__main__":
    main()
