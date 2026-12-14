"""M3 : are the rules learned on the COMPLETE graph (which contains the test heads) different from rules learned WITHOUT them?   Protocol: docs/Protocole_M3_declare_avant_execution.md

Three rule sets per graph (all CPU; AMIE 3.5.1 is run by examples/run_m3.sh, never by this module):
  H  the historical CoPCA E8 file (mined with UNKNOWN parameters; reference only)
  F  AMIE 3.5.1 on the complete semantic graph,                 parameters -minhc 0.1 -minc 0.3 -minpca 0.4 -maxad 3
  A  AMIE 3.5.1 on the graph WITHOUT the ORIG test heads,       same parameters
The PRIMARY contrast is F against A (same tool, same parameters: only the removed facts differ).  H against F measures the change of tool and parameters, NOT the effect of the removal.
Functions: prepare (fact files + manifest), convert_amie (raw AMIE output -> E8-like CSV), compare (rule sets), replay (candidate lists the v24 generator would produce under each rule set).
"""
from __future__ import annotations

import csv
import hashlib
import itertools
import json
import re
from pathlib import Path

from .evidence import build_indexes, canonical_fact, ground_rule_pool, ns_retrieve_like, rules_by_head_relation, rules_flat, semantic_facts_v20_order
from .rules import load_rules, parse_rule

AMIE_VERSION = "3.5.1"
AMIE_PARAMS = ("-minhc", "0.1", "-minc", "0.3", "-minpca", "0.4", "-maxad", "3")
TAU = 0.4
E8_COLUMNS = ["Body", "Head", "Head Coverage", "Std_Confidence", "PCA_Confidence", "Positive Examples", "Body size", "PCA Body size", "Functional_variable", "PCA_valid", "PCA_invalid"]


def sha256(path) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for b in iter(lambda: f.read(1 << 20), b""):
            h.update(b)
    return h.hexdigest()


def prepare(kg_nt, test_questions_json, out_dir, name):
    """Write the AMIE input files: all semantic facts (v20 definition) and the same without the ORIG test heads.  Refuses to continue if a test head is not in the graph."""
    out = Path(out_dir); out.mkdir(parents=True, exist_ok=True)
    facts = semantic_facts_v20_order(kg_nt); G = set(facts)
    Q = json.load(open(test_questions_json, encoding="utf-8"))
    removed = {canonical_fact(q["head"]) for q in Q}
    missing = sorted(removed - G)
    if missing:
        raise SystemExit(f"{len(missing)} test head(s) are not in the semantic graph (e.g. {missing[:3]}): the removal would not be what the experiments removed")
    for lab, keep in (("full", facts), ("amputated", [f for f in facts if f not in removed])):
        with open(out / f"{name}_{lab}.tsv", "w", encoding="utf-8") as f:
            for s, p, o in keep:
                f.write(f"{s}\t{p}\t{o}\n")
    with open(out / f"{name}_removed_heads.tsv", "w", encoding="utf-8") as f:
        for h in sorted(removed):
            f.write("\t".join(h) + "\n")
    man = {"kg": name, "kg_file": str(kg_nt), "kg_sha256": sha256(kg_nt), "test_questions": str(test_questions_json), "test_questions_sha256": sha256(test_questions_json), "semantic_facts": len(facts),
           "removed_test_heads": len(removed), "amputated_facts": len(facts) - len(removed), "removed_set": "ORIG test heads only (the BRINK-like questions of v20 and of the v24 ORIG set)",
           "outputs": {p.name: sha256(p) for p in sorted(out.glob(f"{name}_*.tsv"))}}
    (out / f"M3_PREPARE_{name}.json").write_text(json.dumps(man, indent=1))
    return man


def convert_amie(raw_txt, out_csv):
    """Raw AMIE 3 output (tab separated: 'body => head', head coverage, std confidence, PCA confidence, positive examples, body size, PCA body size, functional variable; log lines around)
    to the E8-like CSV the pipeline reads.  PCA_valid / PCA_invalid (CoPCA statistics) are left EMPTY: only the PCA confidence of these rules is meaningful."""
    rows, skipped = [], 0
    for line in open(raw_txt, encoding="utf-8", errors="replace"):
        if "=>" not in line:
            skipped += 1
            continue
        f = line.rstrip("\n").split("\t")
        if len(f) < 8:
            skipped += 1
            continue
        body, head = (x.strip() for x in f[0].split("=>", 1))
        try:
            rows.append([body, head] + [float(x) for x in f[1:4]] + [int(float(x)) for x in f[4:7]] + [f[7].strip(), "", ""])
        except ValueError:
            skipped += 1
    with open(out_csv, "w", newline="", encoding="utf-8") as o:
        w = csv.writer(o); w.writerow(E8_COLUMNS); w.writerows(rows)
    return {"rules": len(rows), "lines_skipped": skipped, "csv": str(out_csv)}


def rule_key(body, head):
    """Canonical key of a rule: variables renamed by the permutation that gives the smallest representation, body atoms sorted."""
    atoms = list(body) + [head]
    vs = sorted({x for a in atoms for x in (a[0], a[2]) if str(x).startswith("?")})
    best = None
    for perm in itertools.permutations(range(len(vs))):
        ren = {v: f"?v{perm[i]}" for i, v in enumerate(vs)}
        r = lambda a: (ren.get(a[0], a[0]), a[1], ren.get(a[2], a[2]))
        cand = (tuple(sorted(r(a) for a in body)), r(head))
        if best is None or cand < best:
            best = cand
    return best


def _load(csv_path):
    rules = load_rules(str(csv_path), nan_policy="pca")
    return {rule_key(r.body, r.head): r for r in rules}


def compare(csv_a, csv_b, tau=TAU, label_a="A", label_b="B"):
    """Rule sets compared as sets of canonical rules, on all rules and on rules with PCA >= tau (the ones the pipeline uses), plus the head relations they cover."""
    A, B = _load(csv_a), _load(csv_b); out = {"a": label_a, "b": label_b}
    for scope, keep in (("all_rules", lambda r: True), (f"pca_ge_{tau}", lambda r: r.pca >= tau)):
        a = {k: r for k, r in A.items() if keep(r)}; b = {k: r for k, r in B.items() if keep(r)}
        common = set(a) & set(b); diffs = [abs(a[k].pca - b[k].pca) for k in common]
        ra, rb = {k[1][1] for k in a}, {k[1][1] for k in b}
        out[scope] = {"rules_a": len(a), "rules_b": len(b), "common": len(common), "only_a": len(set(a) - set(b)), "only_b": len(set(b) - set(a)),
                      "jaccard": round(len(common) / max(len(set(a) | set(b)), 1), 4), "mean_abs_pca_difference_on_common": round(sum(diffs) / len(diffs), 4) if diffs else None,
                      "head_relations_a": len(ra), "head_relations_b": len(rb), "head_relations_only_a": sorted(ra - rb)[:20], "head_relations_only_b": sorted(rb - ra)[:20]}
    return out


def replay(kg_nt, test_questions_json, rule_files: dict, cap=100, max_inferred=4):
    """Candidate lists the v24 generator (ns_retrieve_like, P1 order) produces for the ORIG test questions under each rule set, on the SAME incomplete graph.  rule_files: label -> E8-like CSV.
    The hidden head is never a candidate (as in v24).  Reports, per rule set: questions with a candidate, answer ENTITY in a candidate, and the pairwise share of identical candidate lists.
    Graph on which the groundings (the table that PROPOSES heads) are computed, declared before execution:
      PRIMARY  "incomplete": ground_rule_pool(sorted(GI)) -- nothing derived from the removed test heads reaches the proposal step (leak-proof; the reported result).
      SENSITIVITY "complete": ground_rule_pool(facts of the complete graph) -- what v20/v24 did; the removed heads can then influence WHICH heads are proposed (never the proofs: proofs use GI only).
    In both cases a head in GI or in the removed set is never a candidate, and every proof is built on GI."""
    facts = semantic_facts_v20_order(kg_nt); G = set(facts)
    Q = json.load(open(test_questions_json, encoding="utf-8")); removed = {canonical_fact(q["head"]) for q in Q}
    GI = G - removed; gi_sorted = [f for f in facts if f in GI]; idx = build_indexes(sorted(GI))
    graphs = {"incomplete": gi_sorted, "complete": facts}; lists, rep = {}, {}
    for mode, gfacts in graphs.items():
        lists[mode], rep[mode] = {}, {}
        for lab, path in rule_files.items():
            rules = load_rules(str(path), nan_policy="pca"); rbr = rules_by_head_relation(rules, TAU); rf = rules_flat(rules, TAU)
            GR = ground_rule_pool(gfacts, rf, cap) if rf else []
            L = {}
            for q in Q:
                c = ns_retrieve_like(q["topic_entity"], GI, idx, GR, rbr, q["relation"], removed, max_facts=max_inferred, max_proofs=200, prove_budget=40) if GR else []
                L[q["question_id"]] = [tuple(x["head"]) for x in c]
            lists[mode][lab] = L
            with_c = [q for q in Q if L[q["question_id"]]]
            ans = [q for q in Q if any(q["hard_answer"] in (f[0], f[2]) for f in L[q["question_id"]])]
            rep[mode][lab] = {"rules_pca_ge_tau": len(rf), "groundings": len(GR), "questions": len(Q), "with_a_candidate": len(with_c), "answer_entity_in_a_candidate": len(ans), "candidates_total": sum(len(v) for v in L.values())}
        labs = list(rule_files)
        rep[mode]["pairwise_identical_candidate_lists"] = {f"{a}|{b}": sum(lists[mode][a][q] == lists[mode][b][q] for q in lists[mode][a]) for a, b in itertools.combinations(labs, 2)}
    out = dict(rep["incomplete"]); out["grounding_graph"] = "incomplete (primary)"
    out["sensitivity_grounding_on_complete_graph"] = rep["complete"]
    out["note"] = "same incomplete graph, same generator and cap for every rule set; groundings are recomputed per rule set (cap %d) on the incomplete graph (primary) or on the complete graph (sensitivity, v24 behaviour); the lists are NOT the v24 lists" % cap
    return out
