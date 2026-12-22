"""Generate BRINK v3 questions for pipeline B."""
from __future__ import annotations

import argparse
from collections import Counter, defaultdict
import hashlib
from getpass import getpass
import json
import os
from pathlib import Path
import random
import re
import time
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen


def read_jsonl(path, key="id"):
    rows = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            if line.strip():
                row = json.loads(line)
                if row[key] in rows:
                    raise ValueError(f"Duplicate {key} in {path}: {row[key]}")
                rows[row[key]] = row
    return rows


def write_jsonl(path, rows):
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(path.suffix + ".tmp")
    with tmp.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(row, ensure_ascii=False) + "\n")
    tmp.replace(path)


def fingerprint(value):
    return hashlib.sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def load_questions(brink_dir, split_dir):
    questions = {}
    for split in ("train", "val", "test"):
        path = brink_dir / f"targets_{split}.json"
        for row in json.loads(path.read_text(encoding="utf-8")):
            if row["id"] in questions:
                raise ValueError(f"Duplicate BRINK question: {row['id']}")
            questions[row["id"]] = row
    audit = read_jsonl(split_dir / "question_rule_split.jsonl")
    if questions.keys() != audit.keys():
        raise ValueError("The BRINK questions and held-out rule map have different IDs")
    groups = {split: [r for r in audit.values() if r["split"] == split] for split in ("train", "test")}
    if not all(groups.values()) or sum(map(len, groups.values())) != len(audit):
        raise ValueError("The held-out rule map must partition all targets into non-empty train and test sets")
    for field in ("removed_triple", "rule_family_signature"):
        if {tuple(r[field]) if isinstance(r[field], list) else r[field] for r in groups["train"]} & {
                tuple(r[field]) if isinstance(r[field], list) else r[field] for r in groups["test"]}:
            raise ValueError(f"Train/test overlap in {field}")
    for rid, row in audit.items():
        q = questions[rid]
        if q["removed_triple"] != row["removed_triple"] or q["rule_id"] != row["rule_id"]:
            raise ValueError(f"BRINK data disagree with the split map for {rid}")
    return questions, audit


# Adapted from BRINK's triple-to-question prompt (Appendix D) and the
# entity checks in https://github.com/boschresearch/brink/blob/main/question_generation.py.
QUESTION_METHOD = "brink_random_direction_v3"
BRINK_PROMPT = """You generate questions for a knowledge-graph benchmark.
The input gives one removed triple. Write one natural English question about
the relation. Use the question entity as the starting point and preserve the
meaning and direction of the relation. Copy the question entity exactly once.

The supplied answer entity is one example of a valid answer. Phrase the
question so a reader could give one or several matching answers. Prefer
number-neutral wording such as "Where was … collected?" when it is natural.
When naming a countable answer type, a plural question such as "Which datasets
did … use?" can also accept a single answer. Avoid wording that asks for exactly
one item or assumes a specific number of answers.

Name the type of answer only if it follows from the relation in the given
direction. The example answer may be more specific than other valid answers.
When the relation leaves the type open, ask "What …?" to cover all matches.
For example, for a reverse question about derivedFromDataset, ask what was
derived from the dataset.

Choose idiomatic wording for the relation. Avoid repeating the same noun or
verb when a simpler phrasing preserves the meaning. Leave the answer entity
out of the question and avoid yes/no questions, additional facts, contextual
qualifiers absent from the input, and requests for explanations.
Return just the question on one line.

For the removed triple ("Field Survey A", "collectedAt", "Coastal Station"),
with "Field Survey A" as the question entity, write
"Where was Field Survey A collected?"
For the removed triple ("Report B", "usesDataset", "Archive C"), with
"Archive C" as the question entity, write
"Which reports used Archive C?"
"""


def inverse_index(path):
    index = defaultdict(set)
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            fields = line.rstrip("\n").split("\t")
            if len(fields) >= 3:
                subject, relation, obj = fields[:3]
                index[relation, obj].add(subject)
    return index


def choose_directions(args, questions, audit):
    from kg_names import Namer

    full = inverse_index(args.complete_kg)
    incomplete = inverse_index(args.brink_dir / "incomplete_kg.tsv")
    namer = Namer(args.kg_nt, args.ontology)
    labels = {}
    rng = random.Random(args.direction_seed)
    forward_groups, reverse_groups = defaultdict(list), defaultdict(list)
    candidates = {}
    for rid in sorted(questions):
        source = questions[rid]
        subject, relation, obj = source["removed_triple"]
        forward_groups[relation, subject].append(rid)
        key = (relation, obj)
        if subject not in full[key] or subject in incomplete[key]:
            raise ValueError(f"{rid}: expected target in the complete KG only")
        if key not in labels:
            labels[key] = sorted({namer.answer(node) for node in full[key]})
        answers = labels[key]
        topic = namer.name(obj, avoid=answers)
        if not topic or any(normalized_label(a).strip() and normalized_label(a) in normalized_label(topic)
                            for a in answers):
            continue
        hard = namer.answer(subject)
        train_answers = [hard] + sorted({namer.answer(node) for node in incomplete[key]} - {hard})
        candidates[rid] = dict(source, direction="reverse", topic_id=obj, answer_id=subject,
                               q_entity=topic, hard_answer=hard, answers=answers,
                               train_answers=train_answers, labelled_triple=[hard, source["relation"], topic])
        reverse_groups[key].append(rid)

    def split_of(rid):
        return audit[rid]["split"]

    if any(len({split_of(rid) for rid in group}) > 1 for group in forward_groups.values()):
        raise ValueError("A forward query crosses the rule split. Rebuild it with prepare_held_out_rules.py.")
    reserved = {}
    eligible = {rid for rid, row in candidates.items() if len(row["answers"]) <= args.max_reverse_answers}
    for key, group in reverse_groups.items():
        splits = sorted({split_of(rid) for rid in group if rid in eligible})
        if key not in reserved and splits:
            reserved[key] = rng.choice(splits)
    directed = {}
    for rid in sorted(questions):
        original = questions[rid]
        subject, _, obj = original["removed_triple"]
        key = tuple(original["removed_triple"][1:])
        if rid in eligible and reserved[key] == split_of(rid) and rng.random() < 0.5:
            directed[rid] = candidates[rid]
        else:
            directed[rid] = dict(original, direction="forward", topic_id=subject, answer_id=obj,
                                 labelled_triple=[original["q_entity"], original["relation"], original["hard_answer"]])
    seen = {}
    for rid, row in directed.items():
        key = row["topic_id"], row["removed_triple"][1], row["direction"]
        if seen.setdefault(key, split_of(rid)) != split_of(rid):
            raise ValueError(f"Directed query shared across train and test: {key}")
    stats = {split: dict(Counter(row["direction"] for rid, row in directed.items() if split_of(rid) == split))
             for split in ("train", "test")}
    stats.update(seed=args.direction_seed, reverse_answer_cap=args.max_reverse_answers,
                 reverse_eligible=len(eligible), unique_directed_queries=len(seen),
                 largest_reference_list=max(len(row["answers"]) for row in directed.values()))
    return directed, stats


def question_input(source):
    return {
        "removed_triple": source["labelled_triple"],
        "question_entity": source["q_entity"],
        "answer_entity": source["hard_answer"],
    }


def question_signature(model, source):
    return fingerprint([BRINK_PROMPT, model, source["removed_triple"],
                        question_input(source), source["answers"]])


def normalized_label(text):
    return " " + " ".join(re.findall(r"[^\W_]+(?:[.,]\d+)?", text.casefold())) + " "


def validate_generated_question(text, source):
    if not isinstance(text, str):
        raise ValueError("Expected an English question as text")
    question = text.strip()
    if "\n" in question or "\r" in question or not question.endswith("?"):
        raise ValueError("Expected one question on one line")
    entity = source["q_entity"]
    if question.count(entity) != 1:
        raise ValueError("The question entity must appear exactly once")
    wording = question.replace(entity, " ", 1).strip()
    open_question = r"^(?:(?:to|in|at|from|by|with|on|under|during)\s+)?(?:who|what|which|whose|where|when|how)\b"
    if wording.count("?") != 1 or not re.match(open_question, wording, re.I):
        raise ValueError("Expected an open question about the missing entity")
    normalized_question = normalized_label(question)
    for answer in {*source["answers"], source["hard_answer"]}:
        label = normalized_label(answer)
        if label.strip() and label in normalized_question:
            raise ValueError("A reference answer is present in the question")
    return question


def validate_cached_question(row, model, source):
    if row["signature"] != question_signature(model, source):
        raise ValueError(f"BRINK question cache mismatch for {row['id']}. Choose a fresh shared directory.")
    validate_generated_question(row["question"], source)


def generate_question(model, key, source, attempts=4):
    payload = {
        "model": model, "instructions": BRINK_PROMPT, "store": False,
        "input": json.dumps(question_input(source), ensure_ascii=False),
        "max_output_tokens": 350,
    }
    if model == "gpt-5.4" or model.startswith("gpt-5.4-"):
        payload.update(reasoning={"effort": "none"}, temperature=0)
    for attempt in range(attempts):
        last = attempt + 1 == attempts
        request = Request("https://api.openai.com/v1/responses", method="POST",
                          headers={"Authorization": "Bearer " + key, "Content-Type": "application/json"},
                          data=json.dumps(payload).encode())
        try:
            with urlopen(request, timeout=75) as reply:
                result = json.load(reply)
            parts = [part["text"] for item in result.get("output", [])
                     for part in item.get("content", []) if part["type"] == "output_text"]
            text = validate_generated_question("".join(parts), source)
            return text, result.get("model", model)
        except HTTPError as exc:
            if exc.code == 401:
                error_code = None
                try:
                    error_code = json.load(exc).get("error", {}).get("code")
                except (AttributeError, OSError, ValueError):
                    pass
                finally:
                    exc.close()
                message = ("This IP address is not allowed by the OpenAI project or organization."
                           if error_code == "ip_not_authorized"
                           else "Check the API key and its access to the OpenAI project.")
                raise SystemExit(f"OpenAI authentication failed (HTTP 401). {message}") from None
            status = exc.code
            exc.close()
            if status not in (408, 409, 429, 500, 502, 503, 504) or last:
                raise SystemExit(f"OpenAI Responses API returned HTTP {status}. "
                                 f"Check the local OpenAI project's access to {model}.") from None
        except (ValueError, KeyError) as exc:
            if last:
                raise ValueError(f"Question failed validation after {attempts} API attempt(s). {exc}") from None
            payload["instructions"] = BRINK_PROMPT + "\nThe previous output failed validation. Check the entity and output format."
        except (URLError, TimeoutError):
            if last:
                raise
        time.sleep(2 ** attempt)
    raise RuntimeError("Question generation retries exhausted")


def check_question_split(generated, audit):
    owners = {}
    for rid, entry in generated.items():
        question = normalized_label(entry["question"])
        split = audit[rid]["split"]
        if owners.setdefault(question, split) != split:
            raise ValueError(f"GPT wording duplicated across splits for {rid}. Review {entry['question']!r}")


def generated_path(args):
    return args.shared / f"brink_questions_{args.gpt_model}_{QUESTION_METHOD}.jsonl"


def generate_questions(args, questions, audit):
    path = generated_path(args)
    existing = read_jsonl(path) if path.exists() else {}
    if args.stage == "generate_one":
        if args.question_id not in questions:
            raise SystemExit(f"Unknown BRINK question ID: {args.question_id}")
        ids = [args.question_id]
    elif args.stage == "generate_pilot":
        ids = []
        ordered = ([args.question_id] if args.question_id in audit else [])
        ordered.extend(rid for rid in audit if rid != args.question_id)
        for split in ("train", "test"):
            seen = set()
            for rid in ordered:
                row = audit[rid]
                if row["split"] == split and row["rule_id"] not in seen:
                    seen.add(row["rule_id"])
                    ids.append(rid)
                    if len(seen) == args.pilot_count:
                        break
    else:
        ids = list(questions)
        cached_count = sum(rid in existing for rid in ids)
        print(f"Full BRINK run with {args.gpt_model} ({QUESTION_METHOD})"
              f"\nCached questions: {cached_count:,}/{len(ids):,}", flush=True)
    key = os.environ.get("OPENAI_API_KEY", "").strip()
    if not key and any(rid not in existing for rid in ids):
        key = getpass("OpenAI API key (hidden): ").strip()
        if not key:
            raise SystemExit("An OpenAI API key is required for new questions.")
    args.shared.mkdir(parents=True, exist_ok=True)
    pilot = []
    is_pilot = args.stage == "generate_pilot"
    is_preview = is_pilot or args.stage == "generate_one"
    for pos, rid in enumerate(ids, 1):
        source = questions[rid]
        row = existing.get(rid)
        if is_preview:
            status = "reading cache" if row is not None else f"calling {args.gpt_model}"
            print(f"[{pos}/{len(ids)}] {rid}: {status}", flush=True)
        if row is not None:
            validate_cached_question(row, args.gpt_model, source)
        else:
            try:
                text, api_model = generate_question(args.gpt_model, key, source,
                                                    attempts=1 if args.stage == "generate_one" else 4)
            except ValueError as exc:
                raise SystemExit(f"BRINK {rid}: {exc} Saved questions are available for resuming.") from None
            row = {"id": rid, "signature": question_signature(args.gpt_model, source),
                   "question": text,
                   "question_method": QUESTION_METHOD, "api_model": api_model,
                   "direction": source["direction"], "topic_id": source["topic_id"],
                   "answer_id": source["answer_id"]}
            with path.open("a", encoding="utf-8") as handle:
                handle.write(json.dumps(row, ensure_ascii=False) + "\n")
            existing[rid] = row
        if is_pilot:
            pilot.append(row)
        if is_preview:
            print(f"  Removed triple (labels): {question_input(source)['removed_triple']}\n"
                  f"  Direction: {source['direction']} | Topic: {source['q_entity']}\n"
                  f"  Target answer: {source['hard_answer']} | Reference answers: {len(source['answers'])}\n"
                  f"  GPT: {row['question']}", flush=True)
        elif pos % 25 == 0 or pos == len(ids):
            print(f"Questions ready: {pos}/{len(ids)}", flush=True)
    if args.stage == "generate_all":
        check_question_split(existing, audit)
        print(f"Questions saved to {path}", flush=True)
    if pilot:
        review = args.shared / f"questions_pilot_review_{QUESTION_METHOD}.jsonl"
        write_jsonl(review, pilot)
        openings = Counter(" ".join(r["question"].casefold().split()[:3]) for r in pilot)
        print(f"Repeated question openings: {[(start, n) for start, n in openings.most_common() if n > 1]}", flush=True)
        print(f"Pilot complete. Review file: {review}", flush=True)



def main():
    root = Path(__file__).resolve().parents[1]
    data = root / "data/B"
    results = root / "results/B/03_brink"
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stage", choices=("check", "generate_one", "generate_pilot", "generate_all"), default="generate_all")
    parser.add_argument("--brink-dir", type=Path, default=results / "benchmark")
    parser.add_argument("--split-dir", type=Path, default=results / "held_out_rules")
    parser.add_argument("--shared", type=Path, default=results / "generated")
    parser.add_argument("--complete-kg", type=Path, default=data / "energykg_clean.tsv")
    parser.add_argument("--kg-nt", type=Path, default=data / "energykg.nt")
    parser.add_argument("--ontology", type=Path, default=data / "thirdwave_ontology.ttl")
    parser.add_argument("--gpt-model", default="gpt-5.4")
    parser.add_argument("--direction-seed", type=int, default=42)
    parser.add_argument("--max-reverse-answers", type=int, default=30)
    parser.add_argument("--pilot-count", type=int, default=10)
    parser.add_argument("--question-id", default="test_0004")
    args = parser.parse_args()
    if min(args.pilot_count, args.max_reverse_answers) < 1 or not re.fullmatch(r"[\w.-]+", args.gpt_model):
        parser.error("Invalid question-generation parameters")
    questions, audit = load_questions(args.brink_dir, args.split_dir)
    questions, stats = choose_directions(args, questions, audit)
    if args.stage == "check":
        print(f"{len(questions):,} BRINK targets checked.")
        print(json.dumps(stats, ensure_ascii=False, indent=2))
    else:
        generate_questions(args, questions, audit)


if __name__ == "__main__":
    main()
