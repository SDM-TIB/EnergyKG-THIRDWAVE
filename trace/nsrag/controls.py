"""Controls of the RAG experiment of protocol v24 (gate G-b).

  EntityMasker : every ENTITY is replaced by a fixed-length pseudonym E<6 base-32 characters> derived from a KEYED hash of its name.
      * stable: the same entity gets the same pseudonym in the question, the facts and the expected answer, in every arm and every run (same salt);
      * uninformative: the pseudonym carries nothing of the name, nor of its alphabetical rank (tested);
      * comparable: fixed length, so no pseudonym is a prefix of another when answers are compared;
      * relations stay in clear; LITERAL values (objects that are never a subject in the graph, e.g. `female`, `Yes`) are kept: they are not identifiers.
  make_placebo : the CONTEXT PLACEBO.  For a question q whose real context has n inferred facts, the placebo has n inferred facts taken from OTHER questions of the SAME KG and the SAME target relation,
      with NO entity in common with q (topic, expected answer, declared facts), and the SAME confidence values as the real candidates, so that neither the format nor the confidence cue distinguishes the arms.
Both are audited by `audit_controls` (nothing is assumed: the audit counts residues, collisions, overlaps and exclusions).
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import re
from collections import Counter, defaultdict

CONF_RE = re.compile(r"^INFERRED\(conf=([0-9.]+)\)$")


def value_relations(facts, value_max: int = 5, value_min_support: int = 30) -> set:
    """Relations whose objects are VALUES (at most 5 distinct objects, many facts): their answers (`female`, `Yes`) are not identifiers and cannot be masked."""
    per, sup = defaultdict(set), Counter()
    for _, r, o in facts:
        per[r].add(o); sup[r] += 1
    return {r for r in per if len(per[r]) <= value_max and sup[r] >= value_min_support}


class EntityMasker:
    def __init__(self, entities, salt: str = "nsrag-v24", literals=()):
        self.salt = salt.encode("utf-8")
        self.entities = sorted({str(e) for e in entities} - {str(l) for l in literals})
        self.literals = {str(l) for l in literals}
        self._fwd, self._rev, self.length = {}, {}, 6
        while True:                                            # lengthen if two entities collide (never silently merge them)
            f, r, ok = {}, {}, True
            for e in self.entities:
                p = "E" + base64.b32encode(hmac.new(self.salt, e.encode("utf-8"), hashlib.sha256).digest()).decode("ascii")[: self.length]
                if p in r:
                    ok = False; break
                f[e], r[p] = p, e
            if ok:
                self._fwd, self._rev = f, r; break
            self.length += 1
        # surface forms searched in free text, longest first so that a long name is never partially replaced
        self._variants = []
        for e in self.entities:
            for v in {e, e.replace("_", " ")}:
                if len(v) >= 2:
                    self._variants.append((v, self._fwd[e]))
        self._variants.sort(key=lambda t: -len(t[0]))
        self._pat = re.compile("|".join(re.escape(v) for v, _ in self._variants), re.I) if self._variants else None
        self._lookup = {v.lower(): p for v, p in self._variants}

    @classmethod
    def from_graph(cls, facts, extra=(), salt: str = "nsrag-v24", value_max: int = 5, value_min_support: int = 30, identifier_pattern: str = r"^Q[0-9]+$"):
        """Entities = nodes identified by a name.  VALUES (e.g. `female`, `male`, `Yes`) are kept: they are the objects of a relation with at most 5 distinct objects (binary or ternary categories;
        a threshold of 25 wrongly kept languages and currencies, which are named entities carrying world knowledge) and are never the object of any other relation.  Relation names are never masked (a node that merely shares a relation's name stays in clear)."""
        facts = list(facts)
        rels = {r for _, r, _ in facts}
        per_rel = defaultdict(set); support = Counter()
        for _, r, o in facts:
            per_rel[r].add(o); support[r] += 1
        value_rels = {r for r in rels if len(per_rel[r]) <= value_max and support[r] >= value_min_support}
        as_object_elsewhere = {o for _, r, o in facts if r not in value_rels}
        values = {o for r in value_rels for o in per_rel[r]} - as_object_elsewhere          # a question whose ANSWER is a value (`female`, `Yes`) keeps it in clear: values are not identifiers
        values = {v for v in values if not re.match(identifier_pattern, v)}                # a Wikidata-style identifier (Q10872) is an IDENTIFIER, never a value, however few distinct objects its relation has
        entities = ({s for s, _, _ in facts} | {o for _, _, o in facts} | set(extra)) - values - rels
        return cls(entities, salt, values)

    def pseudonym(self, entity: str) -> str:
        return self._fwd.get(str(entity), str(entity))          # a literal (or unknown token) is returned unchanged

    def fact(self, f):
        s, r, o = f
        return (self.pseudonym(s), r, self.pseudonym(o))

    def text(self, t: str) -> str:
        if self._pat is None:
            return t
        return self._pat.sub(lambda m: self._lookup[m.group(0).lower()], t)

    def mask_question(self, text: str, entities) -> str:
        """Mask ONLY the entities this question is about (topic, answer): global search would rewrite ordinary words that happen to be entity names (`child`, `father`)."""
        for e in sorted({str(x) for x in entities}, key=lambda x: -len(x)):
            if e in self._fwd:
                for v in sorted({e, e.replace("_", " ")}, key=lambda x: -len(x)):
                    text = re.sub(re.escape(v), self._fwd[e], text, flags=re.I)
        return text

    def question_residues(self, masked_text: str, entities) -> list[str]:
        return [v for e in {str(x) for x in entities} if e in self._fwd for v in {e, e.replace("_", " ")} if re.search(re.escape(v), masked_text, re.I)]

    def fact_residues(self, masked_fact) -> list[str]:
        """A masked fact must contain no entity name as subject or object (relations are not checked)."""
        return [x for x in (masked_fact[0], masked_fact[2]) if x in self._fwd]

    def unmask_token(self, p: str) -> str:
        return self._rev.get(p, p)

    def unmask_text(self, t: str) -> str:
        return re.sub(r"E[A-Z2-7]{%d}" % self.length, lambda m: self._rev.get(m.group(0), m.group(0)), t)

    def residues(self, t: str) -> list[str]:
        """Any surface form of an entity name still present in a MASKED text (must be empty)."""
        return [] if self._pat is None else [m.group(0) for m in self._pat.finditer(t)]


def make_placebo(records: dict, seed: int = 42, relabel_conf: bool = True, donor_records: dict | None = None):
    """`records[qid]` = {relation, topic, answer, declared: [fact,...], inferred: [(fact, label),...]} (REAL context of each question, in the KG's own entity names).
    Returns (placebo, audit_rows): placebo[qid] = list of (fact, label) with the same count (and the same confidence values) as the real inferred facts."""
    pool = dict(records)
    if donor_records:
        pool.update({f"donor::{k}": v for k, v in donor_records.items()})          # candidate evidence of questions that are NOT evaluated (generated offline: no LLM call)
    by_rel = defaultdict(list)
    for qid, r in sorted(pool.items()):
        by_rel[r["relation"]].append(qid)
    placebo, rows = {}, []
    for qid, r in sorted(records.items()):
        n = len(r["inferred"])
        if n == 0:
            rows.append({"qid": qid, "n_real": 0, "status": "no real candidate: nothing to replace (identical in every arm)", "donors": 0}); continue
        forbidden = {r["topic"], r["answer"]} | {x for f in r["declared"] for x in (f[0], f[2])} | {x for f, _ in r["inferred"] for x in (f[0], f[2])}
        donors = [d for d in by_rel[r["relation"]] if d != qid]
        order = sorted(donors, key=lambda d: hashlib.sha256(f"{seed}|{qid}|{d}".encode()).hexdigest())
        chosen, used_donors, matched = [], [], 0
        ok = lambda f, loop: (f[0] == f[2]) == loop and not (f[0] in forbidden or f[2] in forbidden or any(f == c[0] for c in chosen))          # a self-loop (a station that is its own sister station) only where the real candidate IS one
        for rf, _ in r["inferred"]:                                            # slot by slot: prefer a donor fact with the SAME FACT RELATION as the real candidate it replaces
            pick = None
            for d in order:
                for f, lab in pool[d]["inferred"]:
                    if f[1] == rf[1] and ok(f, rf[0] == rf[2]):
                        pick = (f, lab, d); break
                if pick: break
            if pick: matched += 1
            else:
                for d in order:
                    for f, lab in pool[d]["inferred"]:
                        if ok(f, rf[0] == rf[2]):
                            pick = (f, lab, d); break
                    if pick: break
            if pick:
                chosen.append((pick[0], pick[1])); used_donors.append(pick[2])
        if len(chosen) < n:
            rows.append({"qid": qid, "n_real": n, "status": f"EXCLUDED: only {len(chosen)} eligible placebo facts of the same relation", "donors": len(set(used_donors))}); continue
        real_labels = [lab for _, lab in r["inferred"]]
        out = [(f, real_labels[i] if relabel_conf else lab) for i, (f, lab) in enumerate(chosen)]
        placebo[qid] = out
        rows.append({"qid": qid, "n_real": n, "status": "ok", "donors": len(set(used_donors)), "donor_ids": sorted(set(used_donors)), "slots_with_the_same_fact_relation": matched})
    return placebo, rows


_OBJSET = {}


def objset(objects_by_relation: dict, rel: str) -> set:
    key = (id(objects_by_relation), rel)
    if key not in _OBJSET:
        _OBJSET[key] = set(objects_by_relation.get(rel, []))
    return _OBJSET[key]


def build_truth_index(facts):
    """(objects by relation, known-true substitutes).  The exclusion set of (subject, relation) holds every known object AND every entity X with (X, relation, subject) in the graph, because a symmetric
    or inverse-like relation (hasNeighbor, isMarriedTo, spouse) makes (subject, relation, X) almost certainly true although it is not stored.  Deliberately conservative."""
    objects_by_relation, true_objects = {}, {}
    for s_, r_, o_ in facts:
        objects_by_relation.setdefault(r_, []).append(o_)
        true_objects.setdefault((s_, r_), set()).add(o_)
        true_objects.setdefault((o_, r_), set()).add(s_)
    return objects_by_relation, true_objects


def make_swapped_placebo(records: dict, objects_by_relation: dict, true_objects: dict, seed: int = 42):
    """PS = SAME SUBJECT, SAME RELATION, SAME CONFIDENCE as each real candidate; only the OBJECT is replaced, by an object of the same relation taken elsewhere in the graph (frequency-weighted, so plausible).
    The substitute is never the subject, never an entity already in the question's context, never a known TRUE object of (subject, relation) in the complete graph (so never a gold answer).
    Unlike the unrelated-facts placebo, a PS fact is about the question's own entity: it cannot be rejected merely because its subject is not the topic.
    Limit (open world): a substitute not known to be true may still be true."""
    import random
    placebo, rows = {}, []
    for qid, r in sorted(records.items()):
        n = len(r["inferred"])
        if n == 0:
            rows.append({"qid": qid, "n_real": 0, "status": "no real candidate"}); continue
        ctx = {x for f in r["declared"] for x in (f[0], f[2])} | {r["topic"], r["answer"]}
        used = set(); sub = [None] * n; preserved = True
        valid = lambda c, s_, rel, o: c != o and c != s_ and c not in ctx and c not in used and c not in true_objects.get((s_, rel), set())
        groups = {}
        for i, ((s_, rel, o), lab) in enumerate(r["inferred"]):
            groups.setdefault(o, []).append(i)                                    # candidates that AGREE on one object keep agreeing: that agreement is a consensus cue the real context has
        for o, idxs in groups.items():
            rng = random.Random(f"{seed}|{qid}|{o}"); first = r["inferred"][idxs[0]][0]; pool = objects_by_relation.get(first[1], []); pick = None
            for _ in range(400):
                if not pool: break
                c = pool[rng.randrange(len(pool))]
                if all(valid(c, r["inferred"][k][0][0], r["inferred"][k][0][1], o) and c in objset(objects_by_relation, r["inferred"][k][0][1]) for k in idxs):
                    pick = c; break
            if pick is not None:
                used.add(pick)
                for k in idxs: sub[k] = pick
            else:                                                                 # no object valid for every slot of the group: independent substitutes, and the pattern is reported as broken
                preserved = preserved and len(idxs) == 1
                for k in idxs:
                    (s_, rel, o2), lab = r["inferred"][k]; pool = objects_by_relation.get(rel, []); rng = random.Random(f"{seed}|{qid}|{k}|{o2}")
                    for _ in range(400):
                        if not pool: break
                        c = pool[rng.randrange(len(pool))]
                        if valid(c, s_, rel, o2): sub[k] = c; used.add(c); break
        if any(x is None for x in sub):
            rows.append({"qid": qid, "n_real": n, "status": "EXCLUDED: no eligible substitute object"}); continue
        out = [((r["inferred"][k][0][0], r["inferred"][k][0][1], sub[k]), r["inferred"][k][1]) for k in range(n)]
        placebo[qid] = out; rows.append({"qid": qid, "n_real": n, "status": "ok", "pattern_preserved": preserved})
    return placebo, rows


def audit_controls(records: dict, masker: EntityMasker, placebo: dict, rows: list, questions: dict, donor_records: dict | None = None) -> dict:
    """Counts, never assumes.  `questions[qid]` = {question, answer, topic}."""
    out = {}
    ents = masker.entities
    pseud = [masker.pseudonym(e) for e in ents]
    out["masking"] = {"entities": len(ents), "literals_kept": len(masker.literals), "literals": sorted(masker.literals)[:10], "pseudonym_length": masker.length + 1, "injective": len(set(pseud)) == len(pseud),
                      "all_same_length": len({len(p) for p in pseud}) <= 1}
    # no alphabetical information in the pseudonym: Spearman correlation between the rank of the name and the rank of the pseudonym
    import numpy as np
    if len(ents) >= 3:
        rn = np.argsort(np.argsort(ents)); rp = np.argsort(np.argsort(pseud)); out["masking"]["spearman_name_rank_vs_pseudonym_rank"] = round(float(np.corrcoef(rn, rp)[0, 1]), 4)
    # residues and round trip over every masked string of the experiment
    resid, strings, rt_fail, qmask_changed = [], 0, 0, 0
    for qid, r in records.items():
        q = questions[qid]; qents = [q["topic"], q["answer"]]
        mq = masker.mask_question(q["question"], qents); strings += 1; qmask_changed += int(mq != q["question"])
        rs = masker.question_residues(mq, qents)
        if rs:
            resid.append((qid, "question", rs[:3]))
        for f in r["declared"] + [x for x, _ in r["inferred"]] + [x for x, _ in placebo.get(qid, [])]:
            strings += 1; rs = masker.fact_residues(masker.fact(f))
            if rs:
                resid.append((qid, "fact", rs[:3]))
        for e in {q["topic"], q["answer"]} | {x for f in r["declared"] for x in (f[0], f[2])}:
            if e in masker._fwd and masker.unmask_token(masker.pseudonym(e)) != e:
                rt_fail += 1
    out["masking"]["questions_whose_answer_is_a_value_kept_in_clear"] = sum(q["answer"] in masker.literals for q in questions.values())
    out["masking"].update({"masked_strings_checked": strings, "questions_whose_text_changed": qmask_changed, "strings_with_a_residual_entity_name": len(resid), "residue_examples": resid[:5], "round_trip_failures": rt_fail})
    # entity names that coincide with relation names or template words (over-masking risk)
    rels = {f[1] for r in records.values() for f in r["declared"] + [x for x, _ in r["inferred"]]}
    out["masking"]["entity_names_equal_to_a_relation_name"] = sorted(e for e in ents if e in rels)[:10]
    # placebo
    ok = [x for x in rows if x["status"] == "ok"]; excl = [x for x in rows if x["status"].startswith("EXCLUDED")]; none = [x for x in rows if x["n_real"] == 0]
    cnt_mismatch = overlap = fmt_mismatch = conf_mismatch = rel_mismatch = 0; used = Counter()
    for x in ok:
        qid = x["qid"]; r = records[qid]; pl = placebo[qid]
        forb = {r["topic"], r["answer"]} | {y for f in r["declared"] for y in (f[0], f[2])} | {y for f, _ in r["inferred"] for y in (f[0], f[2])}
        cnt_mismatch += len(pl) != len(r["inferred"])
        overlap += any(f[0] in forb or f[2] in forb for f, _ in pl)
        fmt_mismatch += any(not CONF_RE.match(lab) for _, lab in pl)
        conf_mismatch += sorted(lab for _, lab in pl) != sorted(lab for _, lab in r["inferred"])
        rel_mismatch += any(({**records, **{f"donor::{k}": v for k, v in (donor_records or {}).items()}})[d]["relation"] != r["relation"] for d in x.get("donor_ids", []))
        used.update(x.get("donor_ids", []))
    out["placebo"] = {"placebo_facts_that_are_self_loops": sum(f[0] == f[2] for pl in placebo.values() for f, _ in pl), "real_candidates_that_are_self_loops": sum(f[0] == f[2] for q_, r in records.items() if q_ in placebo for f, _ in r["inferred"]), "questions": len(rows), "with_a_real_candidate": len(rows) - len(none), "placebo_built": len(ok), "excluded_not_enough_same_relation_facts": len(excl), "no_real_candidate": len(none),
                      "count_mismatch": cnt_mismatch, "format_mismatch": fmt_mismatch, "confidence_values_mismatch": conf_mismatch, "donor_relation_mismatch": rel_mismatch,
                      "questions_where_a_placebo_fact_shares_an_entity_with_the_question": overlap, "max_times_one_question_is_a_donor": max(used.values()) if used else 0,
                      "slots_where_the_placebo_fact_has_the_same_relation_as_the_real_candidate": f"{sum(x.get('slots_with_the_same_fact_relation', 0) for x in ok)} / {sum(x['n_real'] for x in ok)}",
                      "questions_whose_multiset_of_fact_relations_equals_the_real_one": sum(sorted(f[1] for f, _ in placebo[x['qid']]) == sorted(f[1] for f, _ in records[x['qid']]['inferred']) for x in ok),
                      "distinct_donors": len(used), "exclusion_reasons": Counter(x["status"] for x in excl).most_common(3)}
    return out


# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------
# PROMPT-LEVEL audit.  The campaign sends:  <system prompt> + "QUESTION:" + question + "CONTEXT:" + one line "<label> | <subject> | <relation> | <object>" per context fact (src/Generation/answer_generation.py).
# ----------------------------------------------------------------------------------------------------------------------------------------------------------------------
V20_SYSTEM_PROMPT = ("You answer a knowledge-graph question using ONLY the supplied facts.\n"
                     "DECLARED facts are explicit KG facts.\n"
                     "INFERRED(conf=X) facts are derived by symbolic rules with confidence X in [0,1].\n"
                     "SHACL_VALIDATED facts passed the configured SHACL validation.\n"
                     "A CONSTRAINT_STATUS label is an evidence annotation, not a truth claim: "
                     "COMPLIANT means the candidate induced no new SHACL violation, "
                     "CONFLICTING means it induced a new violation, and UNKNOWN means the constraint result is unavailable or unresolved.\n"
                     "Under open-world semantics, absence is not negation and CONFLICTING/UNKNOWN do not mean FALSE.\n"
                     "Return only a comma-separated list of entity names.\n"
                     "Do not explain your reasoning.\n"
                     "If the facts are insufficient, return UNKNOWN.")
V20_PROMPT_SHA256 = "71afe2599beb73bbfa939a7f9b01cf417cdeb295bcfe7aaa2562507c4e722be1"       # recorded in V20_PROTOCOL_MANIFEST.json


def render_prompt(question: str, ctx) -> str:
    lines = [f"{label} | {f[0]} | {f[1]} | {f[2]}" for f, label in ctx]
    return f"{V20_SYSTEM_PROMPT}\n\nQUESTION:\n{question}\n\nCONTEXT:\n" + ("\n".join(lines) if lines else "(none)")


def _ngram_hits(text: str, names: set, nmax: int = 8) -> list[str]:
    toks = [t.strip(".,;:?!()\"'") for t in text.split()]
    hits = []
    for n in range(1, nmax + 1):
        for i in range(len(toks) - n + 1):
            seg = toks[i:i + n]
            for cand in ("_".join(seg), " ".join(seg)):
                if cand in names:
                    hits.append(cand)
    return hits


def audit_prompts(ctx_g1: dict, ctx_n1: dict, placebo: dict, masker: EntityMasker, questions: dict, max_examples: int = 2, swapped: dict | None = None) -> dict:
    """Builds, for every question with a placebo, the three FINAL masked prompts (G1: declared facts only; N1: real context; PL: the real context with the inferred lines replaced by the placebo, same positions)
    and scans the DYNAMIC parts (question and the subject / object of every context line) for any surviving entity name.  Relations and labels are not entity names and are not scanned."""
    names = set(masker.entities)
    arm_names = ["G1", "N1", "PL"] + (["PS"] if swapped is not None else [])
    out = {"questions": 0, "residual_entity_names": {a: 0 for a in arm_names}, "residue_examples": [], "declared_lines_identical_N1_vs_PL": 0, "line_count_identical_N1_vs_PL": 0, "label_multiset_identical_N1_vs_PL": 0,
           "answer_in_prompt": {a: 0 for a in arm_names}, "length_chars": {a: [] for a in arm_names}, "questions_with_a_PS_arm": 0, "ps_facts_about_the_question_topic": 0, "ps_facts": 0, "system_prompt_sha256_matches_manifest": hashlib.sha256(V20_SYSTEM_PROMPT.encode()).hexdigest() == V20_PROMPT_SHA256}
    examples = []
    diffs_ps = []
    for qid, pl in placebo.items():
        if qid not in ctx_n1 or qid not in ctx_g1 or (swapped is not None and qid not in swapped):
            continue                                  # one COMMON population for every arm
        q = questions[qid]; qents = [q["topic"], q["answer"]]; mq = masker.mask_question(q["question"], qents)
        n1 = ctx_n1[qid]; k = 0; pl_ctx = []
        for f, lab in n1:
            if lab.startswith("INFERRED") and k < len(pl):
                pl_ctx.append((pl[k][0], pl[k][1])); k += 1
            else:
                pl_ctx.append((f, lab))
        arms = {"G1": ctx_g1[qid], "N1": n1, "PL": pl_ctx}
        if swapped is not None and qid in swapped:
            k2, ps_ctx = 0, []
            for f, lab in n1:
                if lab.startswith("INFERRED") and k2 < len(swapped[qid]):
                    ps_ctx.append((swapped[qid][k2][0], swapped[qid][k2][1])); k2 += 1
                else:
                    ps_ctx.append((f, lab))
            arms["PS"] = ps_ctx; out["questions_with_a_PS_arm"] += 1
            out["ps_facts"] += len(swapped[qid]); out["ps_facts_about_the_question_topic"] += sum(f[0] == q["topic"] for f, _ in swapped[qid])
        masked = {a: [(masker.fact(f), lab) for f, lab in c] for a, c in arms.items()}
        prompts = {a: render_prompt(mq, c) for a, c in masked.items()}
        out["questions"] += 1
        ans_p = masker.pseudonym(q["answer"])
        for a in arms:
            dyn = mq + "\n" + "\n".join(f"{c[0][0]} {c[0][2]}" for c in masked[a])
            h = _ngram_hits(dyn, names)
            out["residual_entity_names"][a] += len(h)
            if h and len(out["residue_examples"]) < 5:
                out["residue_examples"].append((qid, a, h[:3]))
            out["answer_in_prompt"][a] += int(any(ans_p in (c[0][0], c[0][2]) for c in masked[a]))
            out["length_chars"][a].append(len(prompts[a]))
        if "PS" in prompts:
            diffs_ps.append(abs(len(prompts["N1"]) - len(prompts["PS"])))
        out["declared_lines_identical_N1_vs_PL"] += int([c for c in masked["N1"] if not c[1].startswith("INFERRED")] == [c for c in masked["PL"] if not c[1].startswith("INFERRED")])
        out["line_count_identical_N1_vs_PL"] += int(len(masked["N1"]) == len(masked["PL"]))
        out["label_multiset_identical_N1_vs_PL"] += int(sorted(c[1] for c in masked["N1"]) == sorted(c[1] for c in masked["PL"]))
        if len(examples) < max_examples and any(l.startswith("INFERRED") for _, l in n1):
            examples.append({"qid": qid, **{f"prompt_{a}": prompts[a] for a in prompts}})
    import numpy as np
    L = out["length_chars"]
    out["length_chars"] = {a: {"mean": round(float(np.mean(v)), 1) if v else None} for a, v in L.items()}
    if diffs_ps:
        out["mean_abs_length_difference_N1_vs_PS_chars"] = round(float(np.mean(diffs_ps)), 2); out["max_abs_length_difference_N1_vs_PS_chars"] = int(max(diffs_ps))
    if L["N1"]:
        d = np.abs(np.array(L["N1"]) - np.array(L["PL"])); out["mean_abs_length_difference_N1_vs_PL_chars"] = round(float(d.mean()), 2); out["max_abs_length_difference_N1_vs_PL_chars"] = int(d.max())
    out["examples"] = examples
    return out
