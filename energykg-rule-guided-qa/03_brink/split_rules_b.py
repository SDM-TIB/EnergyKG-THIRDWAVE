"""Prepare THIRDWAVE experiment 1: rule-family held-out No-CoT vs MetaMine.

This is deliberately a *consumer* of the existing BRINK benchmark: it never runs
AMIE, SPaRKLE, or BRINK question generation.  It re-partitions existing questions
by conservative rule families, generates only CoTs newly needed for train, and
writes identical prompts for both conditions.
"""
from pathlib import Path
import sys
sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "04_cots"))
from collections import Counter, defaultdict
import argparse
import json
import random
import re
import statistics
import itertools

from kg_names import Namer
from make_question_cots import parse_rule, bind, rule_in_words

SYSTEM = ("You answer questions about renewable energy studies using the facts of a knowledge graph. "
          "Some facts are missing from the graph and must be inferred from the others. "
          "Write each answer exactly as the name appears in the facts. "
          "If there are several answers, separate them with commas.")


def var(x): return x.startswith("?")


def rule_signature(rule, abstract_constants=False):
    """Alpha-invariant signature.  The abstract form groups near variants that
    differ only in grounded constants, while preserving relations and join shape."""
    body, head = parse_rule(rule)
    variables = sorted({x for atom in body + [head] for x in (atom[0], atom[2]) if var(x)})
    # Choose the lexicographically smallest representation over every variable
    # renaming.  Thus both AMIE variable names and body-atom order are irrelevant.
    candidates = []
    for ordered in itertools.permutations(variables):
        mapping = {v: f"V{i}" for i, v in enumerate(ordered)}
        def term(x): return mapping[x] if var(x) else ("CONST" if abstract_constants else x)
        h = (term(head[0]), head[1], term(head[2]))
        b = sorted((term(a), p, term(c)) for a, p, c in body)
        candidates.append(json.dumps([b, h], separators=(",", ":")))
    return min(candidates)


def make_cot(q, namer, incomplete):
    """The existing make_question_cots.py format, for one newly-train question."""
    s, p, o = q["removed_triple"]
    atoms, head = parse_rule(q["rule"])
    facts = [tuple(x) for x in q["evidence"]]
    seed = {head[0]: s, head[2]: o} if var(head[2]) else {head[0]: s}
    binding = bind(atoms, facts, seed)
    if binding is None:
        raise ValueError(f"{q['id']}: rule does not match evidence")
    answers = q["answers"]
    answer_entities = set(incomplete[p].get(s, [])) | {o}
    rule_text, letters = rule_in_words(namer, atoms, head, binding)
    assignments = ", ".join(f"{letters[v]} = {namer.name(e, answers, answer_entities)}"
                            for v, e in binding.items() if v in letters)
    others = [namer.answer(x) for x in incomplete[p].get(s, []) if x != o]
    hard = q["hard_answer"]
    lines = [f"The question asks for the '{namer.relation(p)}' of {q['q_entity']}.",
             "Facts in the knowledge graph:"]
    lines += [f"- {namer.fact(t, answers, answer_entities)}" for t in facts]
    lines += [f"Rule (PCA confidence {float(q['pca_conf']):.2f}): {rule_text}",
              f"With {assignments}, every condition of the rule holds.",
              f"Therefore: ({q['q_entity']}, {namer.relation(p)}, {hard})."]
    if others: lines.append(f"The graph also gives: {', '.join(others)}.")
    target = "<think>\n" + "\n".join(lines) + "\n</think>\n\n" + ", ".join([hard] + others)
    return {"id": q["id"], "question": q["question"], "q_entity": q["q_entity"],
            "relation": q["relation"], "target": target, "answers": answers,
            "hard_answer": hard, "rule_id": q["rule_id"], "rule_text": rule_text,
            "pca_conf": q["pca_conf"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--brink-dir", type=Path, required=True)
    ap.add_argument("--cots", type=Path)
    ap.add_argument("--audit-only", action="store_true",
                    help="split target metadata without questions, prompts or CoTs")
    ap.add_argument("--kg-nt", type=Path, required=True)
    ap.add_argument("--ontology", type=Path, required=True)
    ap.add_argument("--output", type=Path, required=True)
    ap.add_argument("--seed", type=int, default=42)
    ap.add_argument("--train-ratio", type=float, default=.80)
    ap.add_argument("--overwrite-generated", action="store_true", help="replace only this script's generated data files")
    args = ap.parse_args()
    if not 0 < args.train_ratio < 1:
        ap.error("--train-ratio must be between 0 and 1")
    if not args.audit_only and args.cots is None:
        ap.error("creating training files requires --cots")
    generated_names = ("train_nocot.jsonl", "train_metamine.jsonl", "test.jsonl", "reference_answers.jsonl",
                       "question_rule_split.jsonl", "generated_train_cots.jsonl", "split_summary.txt", "examples.txt")
    if args.output.exists() and not args.overwrite_generated:
        raise SystemExit(f"Refusing to overwrite {args.output}")
    args.output.mkdir(parents=True, exist_ok=True)
    if args.audit_only:
        generated_names = ("question_rule_split.jsonl", "split_summary.txt")
    if args.overwrite_generated:
        for name in generated_names:
            (args.output / name).unlink(missing_ok=True)
    qs = []
    source = "targets" if args.audit_only else "questions"
    for old in ("train", "val", "test"):
        for q in json.loads((args.brink_dir / f"{source}_{old}.json").read_text(encoding="utf-8")):
            q = dict(q); q["original_split"] = old; qs.append(q)
    if len({q['id'] for q in qs}) != len(qs) or any(not q.get("rule") for q in qs):
        raise SystemExit("Question IDs must be unique and every question must carry its rule.")

    # Near family is the deliberately conservative family boundary; exact signature
    # remains recorded so the criterion is auditable.
    signatures = {
        rule: (rule_signature(rule), rule_signature(rule, abstract_constants=True))
        for rule in {q["rule"] for q in qs}
    }
    for q in qs:
        q["exact_rule_signature"], q["rule_family_signature"] = signatures[q["rule"]]

    # Link families that could ask the same forward query about different
    # values of a multivalued relation. Keep the full component together.
    parents = {}
    def root(key):
        while key in parents:
            key = parents[key]
        return key

    query_families = {}
    for q in qs:
        query = tuple(q["removed_triple"][:2])
        family = q["rule_family_signature"]
        a = root(family)
        b = root(query_families.setdefault(query, family))
        if a != b:
            parents[a] = b

    components = defaultdict(list)
    for q in qs:
        components[root(q["rule_family_signature"])].append(q)
    # Weight components by target count to approach the 80% train target.
    rng = random.Random(args.seed)
    groups = list(components.items()); rng.shuffle(groups)
    groups.sort(key=lambda x: len(x[1]), reverse=True)
    target = round(len(qs) * args.train_ratio)
    train_keys, n_train = set(), 0
    for key, items in groups:
        # Add a complete group iff it gets closer to the desired question count.
        if abs((n_train + len(items)) - target) < abs(n_train - target):
            train_keys.add(key); n_train += len(items)
    # A degenerate all-test outcome is impossible here, but make invariant explicit.
    if not train_keys or len(train_keys) == len(groups): raise SystemExit("Could not make a non-empty held-out split")
    for q in qs:
        q["split"] = "train" if root(q["rule_family_signature"]) in train_keys else "test"
    train, test = [q for q in qs if q["split"] == "train"], [q for q in qs if q["split"] == "test"]

    out = args.output

    def write_jsonl(name, rows):
        (out/name).write_text("".join(json.dumps(x, ensure_ascii=False)+"\n" for x in rows), encoding="utf-8")
    # Retain all linkage required to audit each question, rule, target fact and evidence.
    map_rows = []
    for q in sorted(qs, key=lambda x: x["id"]):
        map_rows.append({k:q[k] for k in ("id","split","original_split","rule_id","rule","pca_conf","exact_rule_signature","rule_family_signature","removed_triple","evidence","answers","hard_answer")})

    # Hard leakage checks: question, target fact, exact rule and near-rule family are partition-disjoint.
    ids = {s:{q["id"] for q in qs if q["split"] == s} for s in ("train","test")}
    heads = {s:{tuple(q["removed_triple"]) for q in qs if q["split"] == s} for s in ("train","test")}
    exact = {s:{q["exact_rule_signature"] for q in qs if q["split"] == s} for s in ("train","test")}
    near = {s:{q["rule_family_signature"] for q in qs if q["split"] == s} for s in ("train","test")}
    queries = {s: {fact[:2] for fact in heads[s]} for s in ("train", "test")}
    overlaps = {"question_ids":ids['train'] & ids['test'], "target_facts":heads['train'] & heads['test'],
                "forward_queries": queries["train"] & queries["test"],
                "exact_rules":exact['train'] & exact['test'], "near_rule_families":near['train'] & near['test']}
    if any(overlaps.values()): raise SystemExit(f"Split leakage: { {k:len(v) for k,v in overlaps.items()} }")
    n_rules = {s:len({q['rule_id'] for q in qs if q['split']==s}) for s in ('train','test')}
    n_exact = {s:len(exact[s]) for s in ('train','test')}; n_near = {s:len(near[s]) for s in ('train','test')}
    summary = ["THIRDWAVE experiment 1 — held-out rule families", f"seed: {args.seed}",
               f"targets: train {len(train)} ({len(train)/len(qs):.2%}), test {len(test)} ({len(test)/len(qs):.2%})",
               f"AMIE rule IDs represented: train {n_rules['train']}, test {n_rules['test']}",
               f"alpha-equivalent rule signatures: train {n_exact['train']}, test {n_exact['test']}",
               f"near-rule families (constants abstracted): train {n_near['train']}, test {n_near['test']}",
               f"split components (families linked by shared forward queries): {len(components)}",
               "overlap checks (all must be 0): " + ", ".join(f"{k}={len(v)}" for k,v in overlaps.items())]
    write_jsonl("question_rule_split.jsonl", map_rows)
    if args.audit_only:
        (out / "split_summary.txt").write_text("\n".join(summary) + "\n", encoding="utf-8")
        print("\n".join(summary))
        return

    # Build exactly the same graph context for both targets, following the existing
    # build_finetune_data.py context policy and deterministic per-question shuffle.
    namer = Namer(args.kg_nt, args.ontology)
    facts_of, sp = defaultdict(list), defaultdict(lambda: defaultdict(list))
    for line in (args.brink_dir / "incomplete_kg.tsv").read_text(encoding="utf-8").splitlines():
        t = tuple(line.split("\t")[:3])
        if len(t) != 3: continue
        facts_of[t[0]].append(t); facts_of[t[2]].append(t); sp[t[1]][t[0]].append(t[2])
    def prompt(q):
        local_rng = random.Random(f"{args.seed}:{q['id']}")
        s, p, _ = q["removed_triple"]; evidence = [tuple(x) for x in q["evidence"]]
        hop1 = [t for t in facts_of[s] if t not in evidence]
        neighbours = {x for t in facts_of[s] for x in (t[0], t[2]) if x != s and namer.is_instance(x)}
        hop2 = [t for x in sorted(neighbours) for t in facts_of[x]]
        local_rng.shuffle(hop1); local_rng.shuffle(hop2)
        chosen = list(dict.fromkeys(evidence + hop1 + hop2))[:max(60, len(evidence))]
        local_rng.shuffle(chosen)
        ae = set(sp[p].get(s, [])) | {q["removed_triple"][2]}
        text = "Facts:\n" + "\n".join(f"- {namer.fact(t, q['answers'], ae)}" for t in chosen)
        text += f"\n\nQuestion: {q['question']}"
        return chosen, [{"role":"system", "content":SYSTEM}, {"role":"user", "content":text}]

    old_cots = {json.loads(line)["id"]: json.loads(line) for line in args.cots.read_text(encoding="utf-8").splitlines() if line}
    generated = []
    cots = {}
    for q in train:
        cot = old_cots.get(q["id"])
        if cot is None:
            cot = make_cot(q, namer, sp); generated.append(q["id"])
        cots[q["id"]] = cot
    if len(cots) != len(train): raise SystemExit("A new train question has no CoT")

    no, meta, common, gold = [], [], [], []
    contexts = {}
    for q in qs:
        ctx, messages = prompt(q); contexts[q["id"]] = ctx
        if q["split"] == "train":
            target_cot = cots[q["id"]]["target"]
            target_no = target_cot.split("</think>", 1)[1].strip()
            no.append({"id":q["id"], "messages":messages + [{"role":"assistant", "content":target_no}]})
            meta.append({"id":q["id"], "messages":messages + [{"role":"assistant", "content":target_cot}]})
        else:
            common.append({"id":q["id"], "messages":messages})
            gold.append({k:q[k] for k in ("id", "question", "answers", "hard_answer")})

    write_jsonl("train_nocot.jsonl", no)
    write_jsonl("train_metamine.jsonl", meta)
    write_jsonl("test.jsonl", common)
    write_jsonl("reference_answers.jsonl", gold)
    write_jsonl("generated_train_cots.jsonl", [cots[i] for i in generated])
    sizes = [len(contexts[q["id"]]) for q in qs]
    summary.extend([
        f"new CoTs generated only for moved val/test questions: {len(generated)}",
        f"reused existing train CoTs: {len(train) - len(generated)}",
        f"context facts/question: mean {statistics.mean(sizes):.1f}, min {min(sizes)}, max {max(sizes)}",
    ])
    (out/"split_summary.txt").write_text("\n".join(summary)+"\n", encoding="utf-8")
    examples = []
    # Keep the human-readable held-out example complete but reasonably short.
    for q in (train[:1] + [min(test, key=lambda item: len(contexts[item["id"]]))]):
        _, messages = prompt(q)
        examples.append(f"### {q['id']} ({q['split']}; rule {q['rule_id']})\n\n[SYSTEM]\n{messages[0]['content']}\n\n[USER]\n{messages[1]['content']}\n\n[REFERENCE ANSWER]\n{', '.join(q['answers'])}\n")
        if q['split']=='train': examples.append(f"[METAMINE TARGET]\n{cots[q['id']]['target']}\n\n[NO-COT TARGET]\n{cots[q['id']]['target'].split('</think>',1)[1].strip()}\n")
    (out/"examples.txt").write_text("\n".join(examples), encoding="utf-8")
    print("\n".join(summary))

if __name__ == "__main__": main()
