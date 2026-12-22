"""Select the removed facts, reference answers and evidence for BRINK question generation."""
from pathlib import Path
from collections import defaultdict, Counter
import json
import random
import re

from kg_names import Namer      # kg_names.py must be in the same folder as this script

ROOT = Path(__file__).resolve().parents[1]
KG_FILE = ROOT / "data/B/energykg_clean.tsv"
SPLIT_DIR = ROOT / "results/B/02_sparkle/classified"
FULL_KG_NT = ROOT / "data/B/energykg.nt"
ONTOLOGY_TTL = ROOT / "data/B/thirdwave_ontology.ttl"
OUTPUT_DIR = ROOT / "results/B/03_brink/benchmark"

N_PER_RULE = 30            # BRINK: up to 30 groundings per rule
MAX_ANSWER_SHARE = 0.05    # cap per hard answer as a fraction of the pre-cap target count
SPLIT = (0.8, 0.1, 0.1)    # train / val / test
SEED = 42
# --------------------------------------------

def local(t):
    return re.split(r"[#/]", t.strip("<>"))[-1]


def inverse_pairs(sp, threshold=0.95):
    pairs = set()
    for p in sp:
        facts = [(x, y) for x, ys in sp[p].items() for y in ys]
        if not facts:
            continue
        for q in sp:
            if sum(1 for x, y in facts if x in sp[q].get(y, ())) / len(facts) >= threshold:
                pairs.add((p, q))
    return pairs


def main():
    split_dir, out = Path(SPLIT_DIR), Path(OUTPUT_DIR)
    groundings_file = split_dir / "groundings_positive.jsonl"
    for path in (Path(KG_FILE), groundings_file, Path(FULL_KG_NT), Path(ONTOLOGY_TTL)):
        if not path.is_file():
            raise SystemExit(f"Missing file: {path}  (edit the settings at the top of this script)")
    out.mkdir(parents=True, exist_ok=True)
    rng = random.Random(SEED)

    # complete KG
    print("Loading KG ...", flush=True)
    triples, seen = [], set()
    sp = defaultdict(lambda: defaultdict(set))
    with open(KG_FILE, encoding="utf-8") as handle:
        for line in handle:
            parts = line.rstrip("\n").split("\t")
            if len(parts) < 3:
                continue
            t = tuple(x.strip() for x in parts[:3])
            if t not in seen:
                seen.add(t)
                triples.append(t)
                sp[t[1]][t[0]].add(t[2])
    inverses = inverse_pairs(sp)
    inverse_of = defaultdict(set)
    for p, q in inverses:
        inverse_of[p].add(q)

    namer = Namer(FULL_KG_NT, ONTOLOGY_TTL)

    # 1-2. groundings per rule, sample up to N_PER_RULE distinct heads per rule
    print("Reading positive SPaRKLE groundings ...", flush=True)
    # Each row can contain many proofs. The selection procedure uses the first
    # proof only, so retain just that proof and reuse triples from the clean KG.
    kg_triples = {t: t for t in triples}
    by_rule = defaultdict(list)
    rules = {}
    n_groundings = 0
    with groundings_file.open(encoding="utf-8") as handle:
        for line in handle:
            g = json.loads(line)
            head = kg_triples.get(tuple(g["head"]))
            proof = tuple(kg_triples.get(tuple(fact)) for fact in g["body_facts"][0])
            if head is None or not proof or None in proof:
                raise ValueError(f"Invalid positive grounding on line {n_groundings + 1}")
            rule_id = g["rule_id"]
            rules.setdefault(rule_id, (g["rule"], g["pca_conf"]))
            by_rule[rule_id].append((head, proof))
            n_groundings += 1
    sampled, used_heads = [], set()
    rule_count = len(by_rule)
    for rule_id in sorted(by_rule, key=lambda r: int(r[1:])):
        items = by_rule[rule_id]
        rng.shuffle(items)
        taken = 0
        for head, proof in items:
            if head in used_heads:
                continue
            sampled.append((rule_id, head, proof))
            used_heads.add(head)
            taken += 1
            if taken >= N_PER_RULE:
                break
    del by_rule
    n_sampled = len(sampled)
    print(f"Sampled {n_sampled:,} unique target facts from {rule_count:,} candidate rules.", flush=True)

    # 3. a removed head (or its inverse) must not be evidence of another sampled grounding
    def removed_with_inverse(head):
        s, p, o = head
        return {head} | {(o, q, s) for q in inverse_of.get(p, ())}

    evidence = {fact for _, _, proof in sampled for fact in proof}
    sampled = [row for row in sampled if removed_with_inverse(row[1]).isdisjoint(evidence)]
    n_after_evidence = len(sampled)

    # 4. cap questions sharing the same hard answer
    rng.shuffle(sampled)
    cap = max(1, int(MAX_ANSWER_SHARE * len(sampled)))
    per_answer, capped = Counter(), []
    for row in sampled:
        o = row[1][2]
        if per_answer[o] < cap:
            capped.append(row)
            per_answer[o] += 1
    sampled = capped

    # 5. Prepare target metadata. GPT writes the question later.
    n_capped = len(sampled)
    targets = []
    for rule_id, head, proof in sampled:
        s, p, o = head
        answer_entities = sp[p][s]
        answers = sorted({namer.answer(node) for node in answer_entities})
        subject = namer.name(s, avoid=answers)
        if subject is None:
            continue
        rule, pca_conf = rules[rule_id]
        evidence = list(dict.fromkeys(proof))
        targets.append({
            "answers": answers,
            "hard_answer": namer.answer(o),
            "q_entity": subject,
            "relation": local(p),
            "rule_id": rule_id,
            "rule": rule,
            "pca_conf": pca_conf,
            "removed_triple": head,
            "evidence": evidence,
            "evidence_text": [namer.fact(f, answers, answer_entities) for f in evidence],
        })
    n = len(targets)
    n_train, n_val = int(n * SPLIT[0]), int(n * SPLIT[1])
    parts = {"train": targets[:n_train], "val": targets[n_train:n_train + n_val],
             "test": targets[n_train + n_val:]}

    # 6. incomplete KG
    removed = {}
    for split, items in parts.items():
        for row in items:
            for t in removed_with_inverse(row["removed_triple"]):
                if t in seen:
                    removed[t] = split
    incomplete = [t for t in triples if t not in removed]
    incomplete_set = set(incomplete)
    with (out / "incomplete_kg.tsv").open("w", encoding="utf-8") as f:
        for t in incomplete:
            f.write("\t".join(t) + "\n")
    with (out / "removed_triples.tsv").open("w", encoding="utf-8") as f:
        f.write("subject\tpredicate\tobject\tsplit\n")
        for t, split in removed.items():
            f.write("\t".join(t) + f"\t{split}\n")
    with (out / "removed_val_test.tsv").open("w", encoding="utf-8") as f:
        for t, split in removed.items():
            if split in ("val", "test"):
                f.write("\t".join(t) + "\n")

    for split, items in parts.items():
        for index, row in enumerate(items, 1):
            row["id"] = f"{split}_{index:04d}"
            if any(fact not in incomplete_set for fact in row["evidence"]):
                raise ValueError(f"Evidence fact was removed for {row['id']}")
        (out / f"targets_{split}.json").write_text(
            json.dumps(items, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")

    rel_counts = Counter(q["relation"] for q in targets)
    n_rules = len({q["rule_id"] for q in targets})
    lines = [
        f"Positive SPaRKLE groundings: {n_groundings:,} across {rule_count:,} rules",
        f"Sampled groundings (<= {N_PER_RULE} per rule, one target per head fact): {n_sampled:,}",
        f"After removing heads used as evidence elsewhere: {n_after_evidence:,}",
        f"After limiting each hard answer to {cap:,} targets ({MAX_ANSWER_SHARE:.0%} of pre-cap count): {n_capped:,}",
        f"Dropped because no safe subject label was available: {n_capped - n:,}",
        f"Targets ready for split preparation: {n:,} across {n_rules:,} AMIE rules",
        f"Initial row IDs: train {len(parts['train']):,}, val {len(parts['val']):,}, test {len(parts['test']):,}",
        f"Inverse relation pairs also removed: {', '.join(f'{local(a)}/{local(b)}' for a, b in sorted(inverses)) or 'none'}",
        f"Removed triples: {len(removed):,} -> incomplete KG: {len(incomplete):,} of {len(triples):,} facts",
        "",
        "Targets per relation:",
    ] + [f"  {r:32s} {c:,}" for r, c in rel_counts.most_common()]
    text = "\n".join(lines)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)
    print(f"\nFiles written to {out}")


if __name__ == "__main__":
    main()
