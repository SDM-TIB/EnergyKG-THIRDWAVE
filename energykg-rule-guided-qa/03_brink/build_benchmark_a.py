"""Build a BRINK-style benchmark (questions with known answers) from the THIRDWAVE KG.

Follows the BRINK protocol (Zhou et al., EACL 2026, github.com/boschresearch/brink):
  1. take rule groundings (body + head both in the KG)       -> groundings_positive.jsonl (SPaRKLE split)
  2. sample up to N_PER_RULE groundings per rule
  3. drop a grounding if its head is used as evidence by another sampled grounding
  4. cap the share of questions that have the same answer   (BRINK answer downsampling)
  5. split 8:1:1 into train / val / test
  6. remove every sampled head triple from the KG (and its inverse triple, if the KG has one)
     -> incomplete KG; the body facts stay, so each removed fact can still be inferred
  7. write one question per removed triple from a template; the complete answer set comes
     from the complete KG, the "hard answer" is the removed object

Reads (does not modify): the clean KG, the SPaRKLE split folder, the full KG .nt and the ontology (for names).
Names: kg_names.py (same folder). Paper instances are named by their values, e.g.
  the dataset "Hourly wind speed of Adrar" (paper R713424), not "dataset 006 of paper R713424";
  a name shown with a question never contains one of its answers.

Outputs (in OUTPUT_DIR):
  questions_train.json / questions_val.json / questions_test.json
        id, question, answers, hard_answer + q_entity, relation, rule_id, removed_triple, evidence
  gold_test.json            test questions in the exact format of BRINK's evaluate_brink.py
  incomplete_kg.tsv         KG without the removed triples (input for training and evaluation)
  removed_triples.tsv       every removed triple with its split
  removed_val_test.tsv      removed triples of val + test: exclude them from the CoTs (no leakage)
  summary.txt               counts
"""
from pathlib import Path
from collections import defaultdict, Counter
import json
import random
import re

from kg_names import Namer      # kg_names.py must be in the same folder as this script

# ---------- EDIT YOUR SETTINGS HERE ----------
# Full paths: replace them with yours.
ROOT = Path(__file__).resolve().parents[1]
KG_FILE = str(ROOT / "data/A/energykg_clean.tsv")
SPLIT_DIR = str(ROOT / "results/A/02_sparkle/classified")
FULL_KG_NT = str(ROOT / "data/A/energykg.nt")
ONTOLOGY_TTL = str(ROOT / "data/A/thirdwave_ontology.ttl")
OUTPUT_DIR = str(ROOT / "results/A/03_brink/benchmark")

N_PER_RULE = 30            # BRINK: up to 30 groundings per rule
MAX_ANSWER_SHARE = 0.05    # at most 5% of the questions may share the same hard answer
SPLIT = (0.8, 0.1, 0.1)    # train / val / test
SEED = 42
# --------------------------------------------

PAPER = re.compile(r"(R\d+)__([a-z_]+?)_?(\d+)?$")

# one question template per relation ({s} = the subject's full name)
TEMPLATES = {
    "analyzesEnergyResource": "Which energy resource does {s} analyze?",
    "appliedToVariable": "Which variable is {s} applied to?",
    "characterizesVariable": "Which variable does {s} characterize?",
    "hasTemporalResolution": "What is the temporal resolution of {s}?",
    "usesEnergyResource": "Which energy resource does {s} use?",
    "usesEvaluationMetric": "Which evaluation metric does {s} use?",
    "hasEnergySystemType": "What type of energy system is {s}?",
    "investigatesResearchProblem": "Which research problem does {s} investigate?",
    "hasPerformanceMetricType": "What type of performance metric is {s}?",
    "analysisUsesVariable": "Which variable does {s} use?",
    "hasVariable": "Which variable does {s} contain?",
    "locatedInCountry": "In which country is {s} located?",
    "ofVariable": "Which variable is {s} a value of?",
    "affectsEnergyResource": "Which energy resource does {s} affect?",
    "appliedAtLocation": "At which location is {s} applied?",
    "appliesModel": "Which model does {s} apply?",
    "assessesEnergySystem": "Which energy system does {s} assess?",
    "atLocation": "Which location does {s} refer to?",
    "characterizesLocation": "Which location does {s} characterize?",
    "collectedAt": "Where was {s} collected?",
    "conductedAt": "Where was {s} conducted?",
    "datasetContainsObservation": "Which observation does {s} contain?",
    "derivedFromDataset": "From which dataset is {s} derived?",
    "employsAnalysis": "Which analysis does {s} employ?",
    "employsModel": "Which model does {s} employ?",
    "evaluatedAt": "Where was {s} evaluated?",
    "evaluatedAtLocation": "At which location was {s} evaluated?",
    "hasEconomicMetricType": "What type of economic metric is {s}?",
    "hasOutputVariable": "What is the output variable of {s}?",
    "observationAtLocation": "At which location was {s} made?",
    "observationOfVariable": "Which variable does {s} observe?",
    "reportedInStudy": "In which study is {s} reported?",
    "reportsCharacterization": "Which resource characterization does {s} report?",
    "usesDataset": "Which dataset does {s} use?",
    "usesEstimationMethod": "Which estimation method does {s} use?",
    "characterizesEnergyResource": "Which energy resource does {s} characterize?",
    "hasPerformanceMetric": "Which performance metric does {s} have?",
    "measuresVariable": "Which variable does {s} measure?",
    "performanceMetricUsesVariable": "Which variable does {s} use?",
    "producedByApplication": "Which model application produced {s}?",
    "hasInputVariable": "What is an input variable of {s}?",
    "identifiedInStudy": "In which study is {s} identified?",
    "usesTool": "Which software tool does {s} use?",
}
GENERIC_TEMPLATE = "What is the '{r}' of {s}?"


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
    by_rule = defaultdict(list)
    with groundings_file.open(encoding="utf-8") as handle:
        for line in handle:
            g = json.loads(line)
            by_rule[g["rule_id"]].append(g)
    sampled, used_heads = [], set()
    for rule_id in sorted(by_rule, key=lambda r: int(r[1:]) if r[1:].isdigit() else r):
        items = by_rule[rule_id]
        rng.shuffle(items)
        taken = 0
        for g in items:
            head = tuple(g["head"])
            if head in used_heads:
                continue
            sampled.append(g)
            used_heads.add(head)
            taken += 1
            if taken >= N_PER_RULE:
                break
    n_sampled = len(sampled)

    # 3. a removed head (or its inverse) must not be evidence of another sampled grounding
    def removed_with_inverse(head):
        s, p, o = head
        return {head} | {(o, q, s) for q in inverse_of.get(p, ())}

    while True:
        evidence = Counter()
        for g in sampled:
            for f in g["body_facts"][0]:
                evidence[tuple(f)] += 1
        kept = [g for g in sampled
                if not any(evidence[t] for t in removed_with_inverse(tuple(g["head"])))]
        if len(kept) == len(sampled):
            break
        sampled = kept
    n_after_evidence = len(sampled)

    # 4. cap questions sharing the same hard answer
    rng.shuffle(sampled)
    cap = max(1, int(MAX_ANSWER_SHARE * len(sampled)))
    per_answer, capped = Counter(), []
    for g in sampled:
        o = g["head"][2]
        if per_answer[o] < cap:
            capped.append(g)
            per_answer[o] += 1
    sampled = capped

    # 5. split 8:1:1
    n = len(sampled)
    n_train, n_val = int(n * SPLIT[0]), int(n * SPLIT[1])
    parts = {"train": sampled[:n_train], "val": sampled[n_train:n_train + n_val], "test": sampled[n_train + n_val:]}

    # 6. incomplete KG
    removed = {}
    for split, items in parts.items():
        for g in items:
            for t in removed_with_inverse(tuple(g["head"])):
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

    # 7. questions
    generic_used, dropped_leak = Counter(), 0
    for split, items in parts.items():
        questions = []
        for g in items:
            s, p, o = g["head"]
            rel = local(p)
            answers = sorted({namer.answer(x) for x in sp[p].get(s, ())})
            subject = namer.name(s, avoid=answers)
            if subject is None:          # every possible name reveals the answer: no fair question
                dropped_leak += 1
                continue
            template = TEMPLATES.get(rel)
            if template is None:
                generic_used[rel] += 1
                question = GENERIC_TEMPLATE.format(r=namer.relation(p), s=subject)
            else:
                question = template.format(s=subject)
            evidence = [list(f) for f in dict.fromkeys(tuple(f) for f in g["body_facts"][0])]   # no repeated fact
            assert all(tuple(f) in incomplete_set for f in evidence), "evidence fact was removed"
            questions.append({
                "id": f"{split}_{len(questions) + 1:04d}",
                "question": question,
                "answers": answers,
                "hard_answer": namer.answer(o),
                "q_entity": subject,
                "relation": rel,
                "rule_id": g["rule_id"],
                "rule": g["rule"],
                "pca_conf": g["pca_conf"],
                "removed_triple": [s, p, o],
                "evidence": evidence,
                "evidence_text": [namer.fact(f, answers, sp[p].get(s, ())) for f in evidence],
            })
        parts[split] = questions
        (out / f"questions_{split}.json").write_text(json.dumps(questions, indent=2, ensure_ascii=False), encoding="utf-8")
        if split == "test":
            gold = [{k: q[k] for k in ("id", "question", "answers", "hard_answer")} for q in questions]
            (out / "gold_test.json").write_text(json.dumps(gold, indent=2, ensure_ascii=False), encoding="utf-8")

    n_id_names = sum(1 for items in parts.values() for q in items if re.search(r" \d+ of paper R\d+", q["q_entity"]))
    rel_counts = Counter(q["relation"] for items in parts.values() for q in items)
    lines = [
        f"Sampled groundings (<= {N_PER_RULE} per rule, one question per head fact): {n_sampled}",
        f"After removing heads used as evidence elsewhere: {n_after_evidence}",
        f"After answer cap ({MAX_ANSWER_SHARE:.0%} max per hard answer): {n}",
        f"Dropped because every name of the question entity reveals the answer: {dropped_leak}",
        f"Question entities named by value: {sum(len(v) for v in parts.values()) - n_id_names}, by id (every value-based name leaks): {n_id_names}",
        f"Questions: train {len(parts['train'])}, val {len(parts['val'])}, test {len(parts['test'])}",
        f"Inverse relation pairs also removed: {', '.join(f'{local(a)}/{local(b)}' for a, b in sorted(inverses)) or 'none'}",
        f"Removed triples: {len(removed)}  -> incomplete KG: {len(incomplete)} of {len(triples)} facts",
        f"Relations without a template (generic question used): {dict(generic_used) or 'none'}",
        "",
        "Questions per relation:",
    ] + [f"  {r:32s} {c}" for r, c in rel_counts.most_common()]
    text = "\n".join(lines)
    (out / "summary.txt").write_text(text + "\n", encoding="utf-8")
    print("\n" + text)
    print(f"\nFiles written to {out}")


if __name__ == "__main__":
    main()
