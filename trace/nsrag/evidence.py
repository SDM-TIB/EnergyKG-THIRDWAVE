"""Symbolic EVIDENCE generator of the v20 campaign, ported faithfully (src/Symbolic_Learning/neurosymbolic_inference.py of the campaign repository), so that the RAG experiment of protocol v24
can use ONE generator for every arm and so that its equivalence with the recorded v20 E2 contexts can be CHECKED instead of assumed (gate G-a).

What the v20 generator does (read in the code, not assumed):
  * CANDIDATES come from a frozen table of GROUNDINGS: forward groundings of the rules on the COMPLETE graph, at most MAX_GROUNDINGS_PER_RULE = 30 per rule (the sampling BRINK uses to build its questions).
    A candidate is a rule head whose SUBJECT is the topic entity (any relation, not only the target relation), absent from the incomplete graph, not excluded, and PROVABLE on the incomplete graph.
  * PROOF: recursive backward chaining on the incomplete graph, depth <= 3, <= 20 proofs per goal, a rule cannot be re-used inside its own proof.
  * ANTI-LEAKAGE GUARD: every removed (test) head is excluded, not only the question's own.
  * ORDER: target relation first, then PCA confidence (descending), then proof count (descending), then rule id, then the fact; the first MAX_NS_FACTS = 8 are returned.
Known consequence for the experiment design: the candidate pool of a topic exists only if the topic appears in the sampled groundings, and BRINK draws its questions from the same groundings.
"""
from __future__ import annotations

from collections import defaultdict

from .kg import local_name

MAX_PROOF_DEPTH, MAX_PROOFS_PER_GOAL, MAX_NS_FACTS, MAX_GROUNDINGS_PER_RULE = 3, 20, 8, 30
MAX_DECLARED_FACTS, CONTEXT_MAX_FACTS = 8, 12


def is_var(x) -> bool:
    return str(x).startswith("?")


def canonical_fact(fact) -> tuple:
    if len(fact) != 3:
        raise ValueError(f"Expected triple of length 3: {fact}")
    return tuple(local_name(x) if not is_var(x) else str(x) for x in fact)


def build_indexes(facts) -> dict:
    by_rel, by_sr, by_or, fs = defaultdict(list), defaultdict(list), defaultdict(list), set()
    for f in facts:
        t = canonical_fact(f); fs.add(t)
        by_rel[t[1]].append(t); by_sr[(t[0], t[1])].append(t); by_or[(t[2], t[1])].append(t)
    return {"rel": by_rel, "sr": by_sr, "or": by_or, "facts": fs}


def _bind(pattern, value, env):
    if is_var(pattern):
        if pattern in env and env[pattern] != value:
            return None
        e = dict(env); e[pattern] = value; return e
    return dict(env) if local_name(pattern) == local_name(value) else None


def _unify(pattern, fact, env):
    e = dict(env)
    for p, v in zip(pattern, fact):
        e = _bind(p, v, e)
        if e is None:
            return None
    return e


def _subst(atom, env):
    return tuple(env.get(x, x) for x in atom)


def _candidate_facts(atom, idx):
    s, r, o = atom
    sb = None if is_var(s) else local_name(s); ob = None if is_var(o) else local_name(o); rb = None if is_var(r) else local_name(r)
    if rb is None:
        return []
    if sb is not None:
        pool = idx["sr"].get((sb, rb), [])
    elif ob is not None:
        pool = idx["or"].get((ob, rb), [])
    else:
        pool = idx["rel"].get(rb, [])
    if ob is not None and sb is not None:
        pool = [t for t in pool if t[2] == ob]
    return pool


def prove_goal(goal, idx, rules_by_rel, max_depth=MAX_PROOF_DEPTH, max_proofs=MAX_PROOFS_PER_GOAL):
    memo = {}

    def prove(atom, env, depth, active_rules):
        atom = _subst(atom, env)
        key = (tuple(atom), tuple(sorted(env.items())), depth, tuple(sorted(active_rules)))
        if key in memo:
            return memo[key]
        if depth > max_depth:
            return []
        results = []
        for fact in _candidate_facts(atom, idx):                    # direct facts support body atoms; a removed goal needs a rule-derived proof
            e = _unify(atom, fact, env)
            if e is not None:
                results.append({"env": e, "proof": [], "depth": depth})
                if len(results) >= max_proofs:
                    break
        rel = local_name(atom[1]) if not is_var(atom[1]) else None
        rules = rules_by_rel.get(rel, []) if rel is not None else [r for rs in rules_by_rel.values() for r in rs]
        if depth < max_depth and len(results) < max_proofs:
            for rule in rules:
                if rule["rule_id"] in active_rules:
                    continue
                e0 = _unify(rule["head"], atom, env)
                if e0 is None:
                    continue
                partial = [{"env": e0, "proof": [], "depth": depth}]
                for body_atom in rule["body"]:
                    nxt = []
                    for p0 in partial:
                        for p1 in prove(body_atom, p0["env"], depth + 1, active_rules | {rule["rule_id"]}):
                            nxt.append({"env": p1["env"], "proof": p0["proof"] + [{"rule_id": rule["rule_id"], "rule_text": rule["text"], "pca_confidence": rule["pca_confidence"],
                                                                                 "body_atom": _subst(body_atom, p1["env"])}] + p1["proof"], "depth": max(p0["depth"], p1["depth"])})
                            if len(nxt) >= max_proofs:
                                break
                        if len(nxt) >= max_proofs:
                            break
                    partial = nxt
                    if not partial:
                        break
                results.extend(partial[:max_proofs - len(results)])
                if len(results) >= max_proofs:
                    break
        memo[key] = results[:max_proofs]
        return memo[key]

    raw = prove(tuple(goal), {}, 0, set())
    uniq, seen = [], set()
    for p in raw:
        sig = (tuple(sorted(p["env"].items())), tuple(x["rule_id"] for x in p["proof"]))
        if sig not in seen:
            seen.add(sig); uniq.append(p)
        if len(uniq) >= max_proofs:
            break
    return uniq


def rules_by_head_relation(rules, tau: float = 0.4, id_format: str = "CoPCA_R{:05d}") -> dict:
    """v20 rule dictionaries (id = position in the source file) grouped by head relation, for the rules whose PCA confidence is >= tau (policy E2)."""
    out = defaultdict(list)
    for i, r in enumerate(rules):
        if r.pca >= tau:
            body = [tuple(a) for a in r.body]
            out[local_name(r.head[1])].append({"rule_id": id_format.format(i), "text": " ".join(" ".join(a) for a in body) + " => " + " ".join(r.head), "head": tuple(r.head), "body": body,
                                               "pca_confidence": float(r.pca)})
    return out


def load_groundings(path: str) -> list[dict]:
    """The frozen table of groundings written by the campaign (`groundings_E2.json`)."""
    import json
    rows = json.load(open(path, encoding="utf-8"))
    return [{"rule_id": str(r["rule_id"]), "rule_text": str(r["rule_text"]), "pca_confidence": float(r["pca_confidence"]), "body": [canonical_fact(a) for a in r["body"]], "head": canonical_fact(r["head"])}
            for r in rows]


def ns_retrieve_like(topic, kg_facts, idx, groundings, rules_by_rel, target_relation=None, exclude_heads=None, max_facts=MAX_NS_FACTS, max_proofs=MAX_PROOFS_PER_GOAL, prove_budget=None) -> list[dict]:
    """Candidates of the v20 generator for ONE topic entity.  `kg_facts` = set of canonical facts of the INCOMPLETE graph, `idx` = build_indexes(kg_facts).
    Each distinct head is proved ONCE (the proof does not depend on the grounding row that proposes it; v20 retried a failed head for every row: same result, wasted time).
    `prove_budget` (default None = v20 behaviour): when a topic has more candidate heads than this, only the first `prove_budget` are proved, taken in the order (target relation first, PCA descending,
    rule id): used for the RANDOM questions, whose larger table of groundings gives hub entities hundreds of candidates."""
    entity = local_name(topic)
    excluded = {canonical_fact(h) for h in (exclude_heads or [])}
    tr = local_name(target_relation) if target_relation is not None else None
    first = {}
    for gr in groundings:
        head = canonical_fact(gr["head"])
        if head[0] != entity or head in first or head in kg_facts or head in excluded:
            continue
        first[head] = gr
    heads = list(first)
    if prove_budget is not None and len(heads) > prove_budget:
        heads.sort(key=lambda h: (0 if (tr is not None and local_name(h[1]) == tr) else 1, -first[h]["pca_confidence"], first[h]["rule_id"], repr(h)))
        heads = heads[:prove_budget]
    candidates = []
    for head in heads:
        proofs = prove_goal(head, idx, rules_by_rel, MAX_PROOF_DEPTH, max_proofs)
        if not proofs:
            continue
        gr = first[head]
        candidates.append({"fact": head, "head": head, "rule_id": gr["rule_id"], "rule_text": gr["rule_text"], "pca_confidence": gr["pca_confidence"], "proof_count": len(proofs), "proofs": proofs})
    candidates.sort(key=lambda x: (0 if (tr is not None and local_name(x["head"][1]) == tr) else 1, -x["pca_confidence"], -x["proof_count"], x["rule_id"], repr(x["fact"])))
    return candidates[:max_facts]


# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
# Forward GROUNDING of the rules on the COMPLETE graph (port of src/Symbolic_Learning/grounding_engine.py), to rebuild the table of groundings with another cap.
# The v20 table keeps at most 30 groundings per rule; the order of the fact index decides which ones.  v20 sorts the triples (rdflib terms as strings), so the order is canonical.
# ---------------------------------------------------------------------------------------------------------------------------------------------------------------------
def semantic_facts_v20_order(nt_path: str) -> list[tuple]:
    """Canonical facts in the order v20 indexes them: triples sorted as strings, duplicates removed, `type` triples and literal objects dropped."""
    import rdflib
    g = rdflib.Graph(); g.parse(str(nt_path), format="nt" if str(nt_path).lower().endswith(".nt") else "turtle")
    triples = sorted(g, key=lambda t: tuple(map(str, t)))
    seen, out = set(), []
    for s, p, o in triples:
        if isinstance(o, rdflib.Literal):
            continue
        key = (str(s), str(p), str(o))
        if key in seen:
            continue
        seen.add(key)
        if local_name(str(p)).lower() in {"type", "rdf:type"}:
            continue
        out.append(canonical_fact(key))
    return out


def rules_flat(rules, tau: float = 0.4, id_format: str = "CoPCA_R{:05d}") -> list[dict]:
    out = []
    for i, r in enumerate(rules):
        if r.pca >= tau:
            body = [tuple(a) for a in r.body]
            out.append({"rule_id": id_format.format(i), "text": " ".join(" ".join(a) for a in body) + " => " + " ".join(r.head), "head": tuple(r.head), "body": body, "pca_confidence": float(r.pca)})
    return out


def ground_rule_forward(rule: dict, idx: dict, max_groundings: int) -> list[dict]:
    envs = [{}]
    for atom in rule["body"]:
        nxt = []
        for env in envs:
            for fact in _candidate_facts(_subst(atom, env), idx):
                e = _unify(atom, fact, env)
                if e is not None:
                    nxt.append(e)
                    if len(nxt) >= max_groundings:
                        break
            if len(nxt) >= max_groundings:
                break
        envs = nxt
        if not envs:
            break
    out = []
    for env in envs:
        head = tuple(env.get(x, x) for x in rule["head"])
        if any(is_var(x) for x in head):
            continue
        out.append({"rule_id": rule["rule_id"], "rule_text": rule["text"], "pca_confidence": rule["pca_confidence"], "body": [_subst(a, env) for a in rule["body"]], "head": head})
    return out


def ground_rule_pool(facts_ordered: list[tuple], rules: list[dict], cap: int) -> list[dict]:
    idx = build_indexes(facts_ordered)
    rows = []
    for rule in rules:
        rows.extend(ground_rule_forward(rule, idx, cap)[:cap])
    return [{"rule_id": r["rule_id"], "rule_text": r["rule_text"], "pca_confidence": r["pca_confidence"], "body": [canonical_fact(a) for a in r["body"]], "head": canonical_fact(r["head"])} for r in rows]
