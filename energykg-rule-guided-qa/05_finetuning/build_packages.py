"""Build both portable training packages from the frozen and current workspace data."""

import argparse
from collections import Counter, defaultdict
import json
from pathlib import Path
import random
import shutil
import sys
from types import SimpleNamespace
from zipfile import ZipFile, ZIP_DEFLATED

from experiment import SETUPS, assemble, context, digest, read_rows, write_json, write_rows

HERE = Path(__file__).resolve().parent
ROOT = HERE.parent
sys.path.insert(0, str(ROOT / "03_brink"))
sys.path.insert(0, str(ROOT / "01_amie"))
from kg_names import Namer, local
from generate_questions_b import QUESTION_METHOD, choose_directions, load_questions, normalized_label, validate_cached_question
from filter_rules import parse_rule, is_var, matches

OLD = ROOT / "results/A/03_brink"
NEW = ROOT / "results/B/03_brink"
DEST = ROOT / "results/05_finetuning"
SEED = 42
COMMON_FILES = ("experiment.py", "gpt.py", "prepare_cots.py",
                "run_training.py", "run_experiments.py", "README.md", "run_training.ipynb")


def proves(head, rule, facts):
    atoms, rule_head, inequalities = rule
    bindings = {}
    for term, value in zip(rule_head, head):
        if is_var(term):
            if bindings.setdefault(term, value) != value:
                return False
        elif term != value:
            return False
    by_p, sp, po = defaultdict(list), defaultdict(lambda: defaultdict(set)), defaultdict(lambda: defaultdict(set))
    for s, p, o in facts:
        by_p[p].append((s, o))
        sp[p][s].add(o)
        po[p][o].add(s)
    assignments = [bindings]
    for atom in atoms:
        assignments = [
            binding | ext for binding in assignments
            for ext in matches(atom, binding, by_p, sp, po)
        ]
    return any(all(b.get(x, x) != b.get(y, y) for x, y in inequalities) for b in assignments)


def old_inputs():
    benchmark = OLD / "benchmark"
    held_out = OLD / "held_out_rules"
    audit = read_rows(held_out / "question_rule_split.jsonl")
    frozen = {row["id"]: row for fold in ("train", "val", "test")
              for row in json.loads((benchmark / f"questions_{fold}.json").read_text(encoding="utf-8"))}
    answers = read_rows(held_out / "train_nocot.jsonl")
    references = read_rows(held_out / "reference_answers.jsonl")
    if frozen.keys() != audit.keys():
        raise ValueError("The old BRINK and held-out files have different IDs")
    for rid, row in frozen.items():
        s, _, o = row["removed_triple"]
        if row["removed_triple"] != audit[rid]["removed_triple"] or row["rule_id"] != audit[rid]["rule_id"]:
            raise ValueError(f"Frozen rule mapping differs for {rid}")
        row.update(direction="forward", topic_id=s, answer_id=o)
        if rid in answers:
            row["frozen_target"] = answers[rid]["messages"][-1]["content"].strip()
        elif row["question"] != references[rid]["question"] or row["hard_answer"] != references[rid]["hard_answer"]:
            raise ValueError(f"Old reference mismatch for {rid}")
    return benchmark, frozen, audit


def new_inputs():
    benchmark = NEW / "benchmark"
    sources, audit = load_questions(benchmark, NEW / "held_out_rules")
    model = "gpt-5.4"
    args = SimpleNamespace(brink_dir=benchmark, complete_kg=ROOT / "data/B/energykg_clean.tsv",
                           kg_nt=ROOT / "data/B/energykg.nt", ontology=ROOT / "data/B/thirdwave_ontology.ttl",
                           direction_seed=42, max_reverse_answers=30)
    questions, _ = choose_directions(args, sources, audit)
    generated = read_rows(NEW / "generated" / f"brink_questions_{model}_{QUESTION_METHOD}.jsonl")
    if generated.keys() != questions.keys():
        raise ValueError("Current BRINK generation is incomplete")
    for rid, row in questions.items():
        validate_cached_question(generated[rid], model, row)
        for field in ("topic_id", "answer_id", "direction"):
            if row[field] != generated[rid][field]:
                raise ValueError(f"GPT direction metadata differs for {rid}")
        row["question"] = generated[rid]["question"]
    return benchmark, questions, audit


def validation_ids(questions, audit, n_val):
    groups, seen, parent = defaultdict(list), {}, {}

    def root(rid):
        while rid in parent:
            rid = parent[rid]
        return rid

    train = [rid for rid in audit if audit[rid]["split"] == "train"]
    for rid in train:
        q = questions[rid]
        for key in ((q["topic_id"], q["removed_triple"][1], q["direction"]), normalized_label(q["question"])):
            other = root(seen.setdefault(key, rid))
            current = root(rid)
            if current != other:
                parent[current] = other
    for rid in train:
        groups[root(rid)].append(rid)
    order = list(groups.values())
    random.Random(SEED).shuffle(order)
    val = set()
    for group in order:
        if len(val) + len(group) <= n_val:
            val.update(group)
        if len(val) == n_val:
            return val
    raise ValueError("Could not allocate the requested validation size")


def prepare_dataset(name, benchmark, questions, audit, n_val, rules_count, root):
    graph_path = benchmark / "incomplete_kg.tsv"
    triples = [tuple(line.rstrip("\n").split("\t")) for line in graph_path.open(encoding="utf-8") if line.strip()]
    facts = set(triples)
    if any(tuple(q["removed_triple"]) in facts for q in questions.values()):
        raise ValueError("A withheld fact appears in an incomplete graph")
    adjacent, forward, reverse = defaultdict(list), defaultdict(set), defaultdict(set)
    namer = Namer(ROOT / "data/B/energykg.nt", ROOT / "data/B/thirdwave_ontology.ttl")
    namer.out.clear()
    namer.into.clear()
    for s, p, o in triples:
        fact = s, p, o
        adjacent[s].append(fact)
        if o != s:
            adjacent[o].append(fact)
        forward[s, p].add(o)
        reverse[o, p].add(s)
        namer.out[s][local(p)].append(o)
        namer.into[o][local(p)].append(s)

    validation = validation_ids(questions, audit, n_val)
    contexts, supervision, gold, reference_proofs, audit_rows = [], [], [], [], []
    query_sets = defaultdict(set)
    qtext_sets = defaultdict(set)
    for rid, q in sorted(questions.items()):
        row = audit[rid]
        split = "val" if rid in validation else row["split"]
        s, p, o = head = tuple(q["removed_triple"])
        topic, hard_id, direction = q["topic_id"], q["answer_id"], q["direction"]
        query_sets[split].add((topic, p, direction))
        qtext_sets[split].add(normalized_label(q["question"]))
        proof = tuple(dict.fromkeys(map(tuple, row["evidence"])))
        rule = parse_rule(row["rule"])
        if not proof or not facts.issuperset(proof) or not proves(head, rule, proof):
            raise ValueError(f"{rid}: stored evidence does not prove the withheld fact on the supplied rule")

        avoid = q["answers"]
        visible = (forward if direction == "forward" else reverse)[topic, p]
        answer_ids = visible | {hard_id}
        hard = q["hard_answer"]
        value_names = {node: (hard if node == hard_id else namer.answer(node)) for node in answer_ids}
        names = {topic: q["q_entity"], **value_names}

        def entity_name(node):
            if node in names:
                return names[node]
            return namer.name(node, avoid=avoid) or namer.id_name(node)

        def render(fact):
            return [entity_name(fact[0]), namer.relation(fact[1]), entity_name(fact[2])]

        def fmt(fact):
            return "(" + ", ".join(render(fact)) + ")"

        atoms, conclusion_atom, inequalities = rule
        variable_map = {}
        def term(x):
            return variable_map.setdefault(x, f"entity {len(variable_map) + 1}") if is_var(x) else entity_name(x)

        abstract_rule = {"if": [[term(a), namer.relation(rel), term(b)] for a, rel, b in atoms],
                         "then": [term(conclusion_atom[0]), namer.relation(p), term(conclusion_atom[2])],
                         "different_entities": [[term(a), term(b)] for a, b in inequalities]}
        premises = [dict(id=index, subject=a, relation=rel, object=b)
                    for index, (a, rel, b) in enumerate(map(render, proof), 1)]
        evidence_text = list(dict.fromkeys(map(fmt, proof)))
        if len(evidence_text) > 60:
            raise ValueError(f"{rid}: evidence exceeds S4 budget")

        rng = random.Random(f"{SEED}:{rid}")
        one_hop = [t for t in adjacent[topic] if t not in proof]
        nearby = sorted({n for t in adjacent[topic] for n in (t[0], t[2])
                         if n != topic and namer.is_instance(n)})
        two_hop = [t for n in nearby for t in adjacent[n] if t not in proof]
        rng.shuffle(one_hop)
        rng.shuffle(two_hop)
        used = set(evidence_text)
        background = []
        for fact in dict.fromkeys(one_hop + two_hop):
            text = fmt(fact)
            if text not in used:
                background.append(text)
                used.add(text)
            if len(background) == 60:
                break

        data_row = dict(id=rid, split=split, question=q["question"], background=background, evidence=evidence_text)
        if (set(context(data_row, "S3")) & set(evidence_text)
                or not set(evidence_text) <= set(context(data_row, "S4"))
                or any(len(context(data_row, setup)) > (5 if setup == "S2" else 60) for setup in SETUPS)):
            raise ValueError(f"{rid}: context policy violation")
        contexts.append(data_row)
        proof_info = dict(id=rid, premises=premises, rule=abstract_rule, conclusion=render(head),
                          hard_answer=hard, direction=direction)
        key = digest([head, direction])
        if split == "test":
            gold.append(dict(id=rid, answers=q["answers"], hard_answer=hard, comparison_key=key))
            reference_proofs.append(proof_info)
        else:
            final = q.get("frozen_target") or ", ".join([hard, *sorted(set(value_names.values()) - {hard})])
            if hard.casefold() not in final.casefold():
                raise ValueError(f"{rid}: training target is missing the withheld answer")
            supervision.append(dict(proof_info, answer_target=final))
        audit_rows.append(dict(row, split=split, source_split=row["split"], comparison_key=key,
                               question_method=name, direction=direction, topic_id=topic, answer_id=hard_id))

    if query_sets["train"] & query_sets["val"] or qtext_sets["train"] & qtext_sets["val"]:
        raise ValueError("Train and validation overlap after grouping")
    overlaps = len((query_sets["train"] | query_sets["val"]) & query_sets["test"])
    if name == "current_3242" and overlaps:
        raise ValueError("Current train and test queries overlap")
    for filename, rows in (("contexts", contexts), ("supervision", supervision), ("reference_answers", gold),
                           ("reference_proofs_test", reference_proofs), ("question_rule_split", audit_rows)):
        write_rows(root / "data" / f"{filename}.jsonl", rows)
    counts = dict(Counter(row["split"] for row in contexts))
    manifest = dict(dataset=name, rules_to_sparkle=rules_count, counts=counts, seed=SEED,
                    source_train_validation_queries_overlapping_test=overlaps,
                    train_rules=len({row["rule_id"] for row in audit_rows if row["split"] == "train"}),
                    test_rules=len({row["rule_id"] for row in audit_rows if row["split"] == "test"}),
                    question_source="frozen BRINK questions" if name == "frozen_175" else "GPT-5.4 BRINK v3")
    write_json(root / "data/manifest.json", manifest)
    return manifest, {row["comparison_key"] for row in gold}


def archive_package(root, zip_path):
    pending = zip_path.with_suffix(".tmp")
    with ZipFile(pending, "w", ZIP_DEFLATED, compresslevel=5) as archive:
        for filename in COMMON_FILES + ("requirements_gpu.txt",):
            archive.write(root / filename, Path(root.name) / filename)
        for folder in ("data", "prepared", "gpt"):
            for file in sorted((root / folder).rglob("*")):
                if file.is_file() and file.suffix in (".json", ".jsonl"):
                    archive.write(file, Path(root.name) / file.relative_to(root))
        if archive.testzip() is not None:
            raise ValueError(f"ZIP integrity test failed for {root.name}")
    pending.replace(zip_path)
    print(zip_path, flush=True)


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--output", type=Path, default=DEST)
    args = parser.parse_args()
    datasets = {}
    for name, input_fn, n_val, rule_count in (
        ("frozen_175", old_inputs, 207, 175),
        ("current_3242", new_inputs, 500, 3242),
    ):
        print(f"Preparing {name}", flush=True)
        root = args.output / name
        root.mkdir(parents=True, exist_ok=True)
        if (root / "gpt").exists() or (root / "runs").exists():
            raise ValueError(f"Choose a fresh --output to preserve work under {root}")
        for filename in COMMON_FILES:
            source_dir = ROOT / "04_cots" if filename in ("gpt.py", "prepare_cots.py") else HERE
            shutil.copy2(source_dir / filename, root / filename)
        shutil.copy2(HERE / "requirements_gpu.txt", root / "requirements_gpu.txt")
        manifest, test_keys = prepare_dataset(name, *input_fn(), n_val, rule_count, root)
        datasets[name] = root, manifest, test_keys
        print(manifest, flush=True)

    shared = set.intersection(*(test for _, _, test in datasets.values()))
    for name, (root, manifest, _) in datasets.items():
        path = root / "data/reference_answers.jsonl"
        refs = read_rows(path)
        write_rows(path, (dict(row, shared_test=row["comparison_key"] in shared) for row in refs.values()))
        manifest["same_withheld_fact_and_direction_in_both_test_sets"] = len(shared)
        write_json(root / "data/manifest.json", manifest)
        assemble(root)
        zip_path = args.output / f"rule_filtering_{name}.zip"
        archive_package(root, zip_path)


if __name__ == "__main__":
    main()
