"""Command line:  python -m nsrag.cli <command> ...

  symbolic       Level S (no LLM): policies P0..P11 on BRINK-style questions or random held-out facts
  leakage        P1 / P8 / P9 / P9f under statistics from G_C (file), recomputed on G_I, and recomputed on G_I with shrinkage
  audit-shapes   P(violation | true) vs P(violation | negative) per shape, with a verdict (useful / inverted / non-discriminating)
  rag            run conditions (Z0, V1, G1, N1, N2, N2s, ...) with an OpenAI-compatible LLM (or --mock)
  export-digimon write Question.json / Corpus.json / graph.graphml for DIGIMON
  manifest       write the provenance manifest
  compare-partitions  per shape: entities violating under standard SHACL vs the CoPCA log (which shape separates the two partitions)
  estimator-decomposition  anchor effect and counting-unit effect of the CoPCA estimator (same pool, only the score changes)
  latency        real latency: full SHACL validation and the differential check of one candidate
  delta-rerank   candidate-level DeltaSHACL: gate / demote the candidates whose addition violates a shape (the test the shape audit supports)
  shape-subsets  P9 vs P1 with the validity partition restricted to one shape or a group (positive / inverted / null controls)
  verify-copca   check the re-implementation of the CoPCA calculator against an E8 file (counts and PCA_valid / PCA_invalid, rule by rule)
  provenance     fact sheet of a KG file (counts, SHA-256) next to the official CoPCA figures
  make-gi        write G_I (the complete graph without the query heads) as N-Triples, for re-running the CoPCA calculator
"""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd


def _load(a):
    from .kg import Graph, incomplete_graph, load_queries, read_triples, sample_random_heldout
    from .rules import load_rules
    from .kg import Canon
    a._canon = Canon.from_nt(a.kg) if getattr(a, 'disambiguate', False) and a.kg.endswith('.nt') else None
    gc = Graph(read_triples(a.kg, canon=a._canon))
    rules = load_rules(a.e8)
    Q = sample_random_heldout(gc, {r.head_relation for r in rules}, a.random_heldout, a.seed) if a.random_heldout else load_queries(a.questions, gc)
    if a.only_relations:
        Q = [q for q in Q if q.relation in set(a.only_relations.split(","))]
    if a.exclude_relations:
        Q = [q for q in Q if q.relation not in set(a.exclude_relations.split(","))]
    return gc, rules, Q


def _shapes(a, gc, Q):
    """ShapeAuditor on G_I (the test heads removed from the RDF graph) and the entities violating a shape there."""
    import rdflib
    from .constraints import ShapeAuditor
    data = rdflib.Graph(); data.parse(a.kg_nt or a.kg, format="nt")
    shapes = rdflib.Graph(); shapes.parse(a.shapes, format="turtle")
    from .constraints import shape_relations
    from .kg import local_name as _ln
    rels, present = shape_relations(shapes), {_ln(str(p)) for p in set(data.predicates())}
    if rels and not (rels & present):                       # a shape file written for ANOTHER graph: every shape-dependent result would be silently empty
        raise SystemExit(f"shape file {a.shapes} does not match this graph: none of its relations {sorted(rels)} occurs in {a.kg_nt or a.kg}")
    if rels and len(rels & present) < len(rels):
        print(f"[warning] shape relations absent from the graph: {sorted(rels - present)}", file=sys.stderr, flush=True)
    return ShapeAuditor(data, shapes, removed={q.head for q in Q}, canon=getattr(a, '_canon', None), free_this=getattr(a, 'free_this', False))


def cmd_symbolic(a):
    from .kge import TransE, hybrid_ranks, kge_only_ranks, summarize
    from .symbolic import Deriver, evaluate, standard_policies
    gc, rules, Q = _load(a)
    gi = gc.without({q.head for q in Q})
    invalid = _shapes(a, gc, Q).violating_entities() if a.shapes else frozenset()
    pol = standard_policies(rules, a.tau, a.smooth_k, (-1, -0.5, -0.25, 0.25, 0.5, 1) if a.lambda_grid else ())
    der = Deriver(gi, rules)
    T = evaluate(Q, der, pol, invalid, reference=next(n for n in pol if n.startswith("P1 ")))
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    T.to_csv(out / "SYMBOLIC_POLICIES.csv", index=False)
    pd.set_option("display.width", 220); pd.set_option("display.max_columns", 20)
    print(T[["policy", "coverage", "Hits@1", "Hits@3", "Hits@10", "MRR", "dMRR_vs_ref", "dMRR_ci_lo", "dMRR_ci_hi", "candidates_per_query"]].round(3).to_string(index=False))
    if a.kge:
        m = TransE(epochs=a.kge_epochs).fit(gi)
        rows = [summarize("KGE alone (TransE, all entities)", kge_only_ranks(Q, m)),
                summarize("Rules P1 + KGE hybrid (SPaRKLE-style, alpha=0.5)", hybrid_ranks(Q, der, pol[next(n for n in pol if n.startswith('P1 '))], m, invalid))]
        K = pd.DataFrame(rows); K.to_csv(out / "SYMBOLIC_KGE_COMPARATOR.csv", index=False); print("\n" + K.round(3).to_string(index=False))


def _read_copca_log(path, canon=None):
    """Violating entities of a CoPCA validation output.  Three formats are read:
      * the raw `targets_violated.log`: lines `!<shape>(entity-IRI),` ;
      * the pipeline's `*_extracted.jsonl`: one JSON object per line whose `text` field holds such a line (JSON escapes the slashes: decode first) ;
      * the `validationReport.ttl` (what the CoPCA calculator itself reads): the objects of `sh:focusNode`.
    The IRI is everything between the first `(` after the shape and the LAST `)` of the line: entity names may contain parentheses (YAGO3-10: `Aaron_Brown_(footballer_born_1980)`);
    stopping at the first `)` truncates them, and a truncated name matches nothing, so that entity silently becomes 'valid'.
    An empty result is an error."""
    import re
    from .kg import local_name
    out = set()
    if str(path).endswith(".ttl"):
        for m in re.finditer(r"sh:focusNode\s+<([^>]+)>", open(path, encoding="utf-8", errors="replace").read()):
            out.add(canon.ent(m.group(1)) if canon is not None else local_name(m.group(1)))
    else:
        pat = re.compile(r"^!?<[^>]*>\((.*)\)$")
        for line in open(path, encoding="utf-8", errors="replace"):
            line = line.strip()
            if line.startswith("{"):
                try:
                    line = json.loads(line).get("text", "")
                except Exception:
                    continue
            m = pat.match(line.strip().rstrip(","))
            if m and m.group(1).startswith("http"):
                out.add(canon.ent(m.group(1)) if canon is not None else local_name(m.group(1)))
    if not out:
        raise ValueError(f"{path}: no violating entity recognised (expected `!<shape>(http://...),` lines, JSON lines with such a `text`, or a validationReport.ttl)")
    return out


def _read_copca_log_by_shape(path, canon=None):
    """{shape local name: set of violating entities} from a CoPCA log (`!<shape>(entity),` raw or in a JSON `text` field)."""
    import re
    from .kg import local_name
    pat = re.compile(r"^!?<([^>]*)>\((.*)\)$")
    out = {}
    for line in open(path, encoding="utf-8", errors="replace"):
        line = line.strip()
        if line.startswith("{"):
            try:
                line = json.loads(line).get("text", "")
            except Exception:
                continue
        m = pat.match(line.strip().rstrip(","))
        if m and m.group(2).startswith("http"):
            out.setdefault(local_name(m.group(1)), set()).add(canon.ent(m.group(2)) if canon is not None else local_name(m.group(2)))
    return out


def cmd_compare_partitions(a):
    """Per shape: entities violating it under STANDARD SHACL semantics (`sh:select` = violation, evaluated by SPARQL) against the CoPCA / Trav-SHACL log.
    Locates WHICH shape separates the two partitions (DB100K: 2,629 entities only in the standard one, 2,230 only in the log)."""
    from .kg import Canon
    a.kg_nt = None
    a._canon = Canon.from_nt(a.kg)
    au = _shapes(a, None, [])
    std = {}
    for sh, f in au.violations():
        std.setdefault(sh, set()).add(f)
    log = _read_copca_log_by_shape(a.copca_violated, a._canon)
    rows = []
    for sh in sorted(set(std) | set(log)):
        S, L = std.get(sh, set()), log.get(sh, set())
        rows.append({"shape": sh, "standard": len(S), "log": len(L), "both": len(S & L), "only_standard": len(S - L), "only_log": len(L - S),
                     "examples_only_standard": sorted(S - L)[:3], "examples_only_log": sorted(L - S)[:3], "select_projection": au.queries.get(sh, "")[:0]})
    T = pd.DataFrame(rows)
    Path(a.out).mkdir(parents=True, exist_ok=True); T.to_csv(Path(a.out) / "PARTITION_BY_SHAPE.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 60)
    print(T.drop(columns=["select_projection"]).to_string(index=False))


def cmd_leakage(a):
    a.disambiguate = not a.merge_local_names                 # default: colliding IRIs kept apart, like the original calculator
    """Leakage control with the EXACT CoPCA definition (constraint-driven-pca-calculator.py re-implemented: `rules.copca_stats`, 100 % identical PCA_valid /
    PCA_invalid on the 312 FrenchRoyalty rules).  Same rule structures in every regime; only what the calculator is allowed to SEE changes.

      A   statistics read from the E8 file                                    (CoPCA calculator, complete graph, CoPCA partition)
      X1  re-implementation, complete graph, CoPCA partition                   (sanity check: must equal A)
      X2  re-implementation, complete graph, standard-SHACL partition on G_C   (partition semantics)
      X3  re-implementation, INCOMPLETE graph, standard-SHACL partition on G_I (counts and partition leak-free)      <- the leak-free regime
      X4  re-implementation, INCOMPLETE graph, CoPCA partition (from G_C)      (partition leak only)
    The validity of entities AT INFERENCE time always comes from G_I.  P9 conditions on the validity of the query topic, P9a on the validity of the entity bound
    to the anchor variable ?a in each derivation (the CoPCA definition)."""
    from .rules import copca_stats, fun_side_table
    from .symbolic import Deriver, evaluate, standard_policies
    gc, rules, Q = _load(a)
    gi = gc.without({q.head for q in Q})
    au_I = _shapes(a, gc, Q)
    inv_I = au_I.violating_entities()
    inv_C = _shapes(a, gc, []).violating_entities()
    inv_cp = _read_copca_log(a.copca_violated, a._canon) if a.copca_violated else None
    print(f"{len(Q)} queries ; violating entities: {len(inv_I)} on G_I, {len(inv_C)} on G_C" + (f", {len(inv_cp)} in the CoPCA log" if inv_cp is not None else "") +
          f" ; functional side of the rules: {fun_side_table(rules)}")
    if inv_cp is not None:                                 # compare the SETS, not only their sizes (equal sizes hid 4,239 truncated names on YAGO3-10)
        ents = gc.entities()
        print(f"partition sets: G_C standard vs CoPCA log: only-standard {len(inv_C - inv_cp)}, only-log {len(inv_cp - inv_C)} ; log entities absent from the KG: {len(inv_cp - ents)}")
        if len(inv_cp - ents) > 0.001 * len(inv_cp):
            print("WARNING: many log entities are not in the graph: names truncated or encoded differently; the CoPCA-partition regimes (X1, X4) are unreliable.")
    cache_C, cache_I = {}, {}                      # the joins are done once per graph; partitions of the same graph only re-count
    regimes = {"A  E8 file (CoPCA calculator on G_C)": rules}
    if inv_cp is not None:
        regimes["X1 re-implementation, G_C, CoPCA partition"] = copca_stats(gc, rules, inv_cp, cache=cache_C)
    regimes["X2 re-implementation, G_C, standard partition on G_C"] = copca_stats(gc, rules, inv_C, cache=cache_C)
    regimes["X3 re-implementation, G_I, standard partition on G_I (leak-free)"] = copca_stats(gi, rules, inv_I, cache=cache_I)
    if inv_cp is not None:
        regimes["X4 re-implementation, G_I, CoPCA partition from G_C"] = copca_stats(gi, rules, inv_cp, cache=cache_I)
    pairs = [("P1 ", ("P9 ", "P9a", "P9f")), ("P0 ", ("P8a",))]
    rows, p9_ranks, p1_ranks = [], {}, {}
    for name, R in regimes.items():
        pol_all = standard_policies(R, a.tau, a.smooth_k)
        der = Deriver(gi, R)
        for ref, others in pairs:
            pol = {n: p for n, p in pol_all.items() if n.startswith((ref,) + others)}
            T, rk = evaluate(Q, der, pol, inv_I, reference=next(n for n in pol if n.startswith(ref)), boot=a.boot, seed=a.seed, return_ranks=True)
            if ref == "P1 ":
                p9_ranks[name] = rk[next(n for n in rk if n.startswith("P9 "))]
                p1_ranks[name] = rk[next(n for n in rk if n.startswith("P1 "))]
            T.insert(0, "regime", name); T.insert(1, "constant_pool_reference", next(n for n in pol if n.startswith(ref)).split(" ")[0])
            T.insert(2, "reference_MRR", float(T.loc[T["policy"].str.startswith(ref), "MRR"].iloc[0]))
            rows.append(T[T["policy"].str.startswith(others)])
    T = pd.concat(rows, ignore_index=True)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True); T.to_csv(out / "LEAKAGE_CONTROL.csv", index=False)
    # Do the regimes actually differ?  (identical results can mean 'no effect' or 'the statistics did not change')
    import numpy as np
    base_name = next(iter(regimes)); base = regimes[base_name]
    diag = []
    for name, R in regimes.items():
        diag.append({"regime": name[:3].strip(), "rules_crossing_tau_vs_A": int(sum((x.pca >= a.tau) != (y.pca >= a.tau) for x, y in zip(R, base))),
                     "rules_PCA_valid_changed_vs_A": int(sum(abs(x.pv - y.pv) > 1e-9 for x, y in zip(R, base))), "rules_PCA_invalid_changed_vs_A": int(sum(abs(x.pi - y.pi) > 1e-9 for x, y in zip(R, base))),
                     "max_abs_dPCA_valid_vs_A": float(max((abs(x.pv - y.pv) for x, y in zip(R, base)), default=0.0)),
                     "P9_queries_rank_changed_vs_A": int(sum(u != v for u, v in zip(p9_ranks[name], p9_ranks[base_name])))})
    D = pd.DataFrame(diag); D.to_csv(out / "LEAKAGE_REGIME_DIFFERENCES.csv", index=False)
    # Why does P9 matter here and not there?  A conditional score can only change a ranking if a query is EXPOSED to a discriminating rule.
    der_A = Deriver(gi, rules); sel = [x.pca >= a.tau for x in rules]; spread = [abs(x.pv - x.pi) for x in rules]
    exposed = exposed_multi = n_multi = topic_inv = distinguishable = 0
    # Exact structural condition.  A rule-level score gives the SAME score to candidates derived by the SAME set of selected rules, so such candidates can never be reordered
    # (by P1, P9 or any rule-level score): `distinct rule sets` is NECESSARY for a rank change, not sufficient.  The invariant `changed but impossible == 0` is checked on the data.
    # Level 3 (candidate-level) test: among queries where a rule-level score cannot act, how many have candidates that DeltaSHACL tells apart?
    k_ranks9, k_ranks1 = p9_ranks[base_name], p1_ranks[base_name]
    n_possible = n_impossible = changed_possible = changed_impossible = mixed_delta_all = mixed_delta_impossible = n_impossible_checked = 0
    actionable = []                                          # per query: >= 2 candidates, NOT all tied under PCA, and exposed to a discriminating rule
    from .symbolic import candidate_scores
    p1 = next(p for n_, p in standard_policies(rules, a.tau, a.smooth_k).items() if n_.startswith("P1 "))
    for k_q, q in enumerate(Q):
        dv = der_A(q.topic, q.relation)
        used = [i for i in dv if sel[i]]
        cands = {y for i in used for y in dv[i]} - set(gi.sp[(q.topic, q.relation)]) - (set(q.gold) - {q.hard})
        topic_inv += q.topic in inv_I
        n_multi += len(cands) >= 2
        non_tied = False
        if len(cands) >= 2:
            sc = candidate_scores(dv, p1, q.topic in inv_I, set(gi.sp[(q.topic, q.relation)]) | (set(q.gold) - {q.hard}))
            non_tied = len(set(round(v, 12) for v in sc.values())) >= 2                  # candidates are NOT all tied under PCA: a rule-level score can reorder them
            distinguishable += non_tied
        if len(cands) >= 2:
            sets = {y: frozenset(i for i in used if y in dv[i]) for y in cands}
            possible = len(set(sets.values())) >= 2
            changed = k_ranks9[k_q] != k_ranks1[k_q]
            n_possible += possible; n_impossible += not possible
            changed_possible += possible and changed; changed_impossible += (not possible) and changed
            st = {au_I.status((q.topic, q.relation, y))["status"] for y in cands} - {"unresolved"}
            mixed = len(st) >= 2
            mixed_delta_all += mixed
            if not possible:
                n_impossible_checked += 1; mixed_delta_impossible += mixed
        is_exposed = any(spread[i] > 0.1 for i in used)
        actionable.append(bool(len(cands) >= 2 and non_tied and is_exposed))
        if is_exposed:
            exposed += 1; exposed_multi += len(cands) >= 2
    pool = [i for i, x in enumerate(rules) if sel[i]]
    from .stats import paired_bootstrap
    x3 = next((k for k in p9_ranks if k.startswith("X3")), None)
    act_stats = {}
    if x3 is not None and any(actionable):
        rr = lambda ranks: np.array([0.0 if r is None else 1.0 / r for r in ranks])
        d = (rr(p9_ranks[x3]) - rr(p1_ranks[x3]))[np.array(actionable)]
        m, lo, hi = paired_bootstrap(d, 5000, a.seed)
        act_stats = {"dMRR_P9_minus_P1_on_actionable_X3": round(m, 4), "ci_lo": round(lo, 4), "ci_hi": round(hi, 4)}
    desc = {"queries": len(Q), "share_topic_entity_invalid": round(topic_inv / len(Q), 4), "pool_rules_PCA_ge_tau": len(pool),
            "share_pool_rules_with_|PV-PI|>0.1": round(sum(spread[i] > 0.1 for i in pool) / max(len(pool), 1), 4),
            "mean_|PV-PI|_pool": round(float(np.mean([spread[i] for i in pool])) if pool else 0.0, 4),
            "queries_exposed_to_a_discriminating_rule": exposed, "queries_with_2plus_candidates": n_multi, "exposed_AND_2plus_candidates": exposed_multi,
            "2plus_candidates_NOT_all_tied_under_PCA": distinguishable, "2plus_candidates_ALL_tied_under_PCA": n_multi - distinguishable,
            "queries_actionable (>=2 candidates, not all tied, exposed)": int(sum(actionable)), **act_stats,
            "2plus_candidates_with_distinct_rule_sets (rank change POSSIBLE)": int(n_possible), "2plus_candidates_all_same_rule_set (rank change IMPOSSIBLE)": int(n_impossible),
            "rank_changed_where_possible": int(changed_possible), "rank_changed_where_impossible (invariant: must be 0)": int(changed_impossible),
            "2plus_candidates_with_mixed_DeltaSHACL_status": int(mixed_delta_all), "same_rule_set_queries_with_mixed_DeltaSHACL_status": int(mixed_delta_impossible)}
    pd.DataFrame([desc]).to_csv(out / "LEAKAGE_DESCRIPTORS.csv", index=False)
    print("\nWhy might P9 matter?  (regime A, P1 pool)"); print(json.dumps(desc, indent=1))
    print("\nDo the regimes differ?  (A = the E8 file)"); print(D.round(4).to_string(index=False))
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 56)
    T["policy"] = T["policy"].str.replace(r" \(CoPCA definition\)| \(PRIMARY\)", "", regex=True)
    print(T[["regime", "constant_pool_reference", "policy", "reference_MRR", "MRR", "dMRR_vs_ref", "dMRR_ci_lo", "dMRR_ci_hi", "queries_multi_candidate", "queries_rank_changed_vs_ref",
             "queries_top1_changed_vs_ref"]].round(3).to_string(index=False))


def cmd_verify_copca(a):
    """Check the re-implementation of the CoPCA calculator against an E8 file: the four counts and PCA_valid / PCA_invalid, rule by rule, on the COMPLETE graph with
    the partition of the CoPCA log, and LOCALISE the disagreements (head relation, number of body atoms, sign of the difference, local-name collisions of the KG file,
    rules whose join exceeded the budget, mismatches that cross the PCA_valid threshold).  `--dump` writes one CSV row per rule."""
    import collections
    from .kg import Graph, iri_collisions, read_triples
    from .rules import copca_stats, load_rules
    from .kg import Canon
    canon = None if a.merge_local_names else Canon.from_nt(a.kg)
    g = Graph(read_triples(a.kg, canon=canon)); rules = load_rules(a.e8); bad = _read_copca_log(a.copca_violated, canon)
    R = rules[: a.max_rules] if a.max_rules else rules
    rep = {}
    T = copca_stats(g, R, bad, report=rep)
    exhausted = set(rep["exhausted"]); n = len(R)
    same = lambda r, t: (r.sv, r.si, r.bv, r.bi) == (t.sv, t.si, t.bv, t.bi) and r.idx not in exhausted
    ok_pv = lambda r, t: abs(r.pv - t.pv) <= 1e-9 and r.idx not in exhausted
    ok_pi = lambda r, t: abs(r.pi - t.pi) <= 1e-9 and r.idx not in exhausted
    eq = lambda f: sum(f(r, t) for r, t in zip(R, T))
    out = {"rules": n, "violating_entities_in_log": len(bad), "budget_exhausted_rules": sorted(exhausted)[:20], "n_budget_exhausted": len(exhausted),
           "identical": {"four_counts": eq(same), "PCA_valid": eq(ok_pv), "PCA_invalid": eq(ok_pi)}}
    out["share_identical"] = {k: round(v / n, 4) for k, v in out["identical"].items()}
    mism = [(r, t) for r, t in zip(R, T) if not same(r, t)]
    by_rel, by_nbody = collections.defaultdict(lambda: [0, 0]), collections.defaultdict(lambda: [0, 0])
    for r, t in zip(R, T):
        for key, d in ((r.head[1], by_rel), (len(r.body), by_nbody)):
            d[key][0] += 1; d[key][1] += not same(r, t)
    out["mismatch_by_head_relation"] = sorted(([k, v[0], v[1]] for k, v in by_rel.items() if v[1]), key=lambda x: -x[2])[:12]
    out["mismatch_by_body_atoms"] = {str(k): {"rules": v[0], "mismatch": v[1]} for k, v in sorted(by_nbody.items())}
    gt = lambda f: sum(f(t) > f(r) for r, t in mism); lt = lambda f: sum(f(t) < f(r) for r, t in mism)
    out["direction_of_count_differences"] = {c: {"recomputed_greater": gt(lambda x, c=c: getattr(x, c)), "recomputed_smaller": lt(lambda x, c=c: getattr(x, c))} for c in ("sv", "si", "bv", "bi")}
    tau = a.tau
    out["PCA_valid_threshold_crossings_at_tau"] = {"tau": tau, "rules": sum((r.pv >= tau) != (t.pv >= tau) for r, t in zip(R, T))}
    ents = g.entities(); absent = sorted(bad - ents)
    out["log_entities_absent_from_kg"] = {"count": len(absent), "of": len(bad), "examples": absent[:8],
                                          "note": "must be 0 (or tiny): a name that is not in the graph is an entity silently counted as VALID (truncated or differently encoded name)"}
    out["kg_file"] = iri_collisions(a.kg)
    out["kg_file"]["renamed_relations"] = len(canon.rel_rename) if canon else 0; out["kg_file"]["renamed_entities"] = len(canon.ent_rename) if canon else 0
    out["first_mismatches"] = [{"rule": r.idx, "body": " ".join(map(" ".join, r.body)), "head": " ".join(r.head), "file": [r.sv, r.si, r.bv, r.bi, round(r.pv, 4), round(r.pi, 4)],
                                "recomputed": [t.sv, t.si, t.bv, t.bi, round(t.pv, 4), round(t.pi, 4)]} for r, t in mism[:6]]
    if a.dump:
        rows = [{"rule": r.idx, "body": " ".join(map(" ".join, r.body)), "head": " ".join(r.head), "head_relation": r.head[1], "n_body": len(r.body), "fun_side": r.fun_side,
                 "budget_exhausted": r.idx in exhausted, "all_counts_identical": same(r, t), "PCA_valid_file": r.pv, "PCA_valid_recomputed": t.pv, "PCA_invalid_file": r.pi,
                 "PCA_invalid_recomputed": t.pi, "sv_file": r.sv, "sv_recomputed": t.sv, "si_file": r.si, "si_recomputed": t.si, "bv_file": r.bv, "bv_recomputed": t.bv,
                 "bi_file": r.bi, "bi_recomputed": t.bi} for r, t in zip(R, T)]
        pd.DataFrame(rows).to_csv(a.dump, index=False); out["dump"] = a.dump
    print(json.dumps(out, indent=1))
    if a.strict:
        problems = []
        if out["log_entities_absent_from_kg"]["count"] > 0:
            problems.append(f"{out['log_entities_absent_from_kg']['count']} log entities are absent from the graph")
        if out["identical"]["PCA_valid"] + out["n_budget_exhausted"] < n or out["identical"]["PCA_invalid"] + out["n_budget_exhausted"] < n:
            problems.append("PCA_valid / PCA_invalid are not reproduced for every computable rule")
        if problems:
            raise SystemExit("verify-copca --strict FAILED: " + "; ".join(problems))


def cmd_shape_subsets(a):
    """Does the entity-conditional policy P9 behave differently when the validity partition is restricted to one shape or to a group of shapes?
    For each subset S the invalid entities are those violating a shape of S ON G_I, the CoPCA statistics are recomputed on G_I with that partition (regime X3, leak-free) and P9 is compared with P1.
    Built-in controls: NONE (empty partition: nothing is invalid, P9 should not differ from PCA) and ALL (every shape)."""
    from .rules import copca_stats
    from .symbolic import Deriver, evaluate, standard_policies
    a.disambiguate = not a.merge_local_names
    gc, rules, Q = _load(a)
    print("[shape-subsets] stage 1/5: graph, rules and questions loaded", file=sys.stderr, flush=True)
    gi = gc.without({q.head for q in Q})
    au = _shapes(a, gc, Q)
    viol = au.violations()
    print("[shape-subsets] stage 2/5: shape violations computed (%d pairs)" % len(viol), file=sys.stderr, flush=True)
    names = sorted({sh for sh, _ in viol} | set(au.queries))
    subsets = {"NONE": set(), "ALL": set(names)}
    for spec in a.subset:
        label, lst = spec.split(":", 1); subsets[label] = set(lst.split(","))
    unknown = {x for S in subsets.values() for x in S} - set(names)
    if unknown:
        raise SystemExit(f"unknown shape(s) {sorted(unknown)}; the shapes are {names}")
    # PLACEBO partitions: random sets of entities with the SAME size as the real partition (ALL), drawn among the entities the shapes target (so the placebo has the same population).
    # If the real partition carries information, P9(real) must beat P9(placebo); a placebo equal to NONE shows that an arbitrary partition adds nothing either.
    import random
    tg = [t for t in au.shape_targets.values() if t is not None]
    pool = sorted(set().union(*tg)) if tg else sorted({x for f in gi.facts for x in (f[0], f[2])})
    k_all = len({f for sh, f in viol if sh in subsets["ALL"]})
    inv_by_label = {label: {f for sh, f in viol if sh in S} for label, S in subsets.items()}
    for j in (1, 2):
        inv_by_label[f"PLACEBO{j}"] = set(random.Random(f"{a.seed}-{j}").sample(pool, min(k_all, len(pool))))
        subsets[f"PLACEBO{j}"] = set()
    # STRUCTURED placebo: the highest-degree entities of the pool (same size).  A random set destroys all structure; this one is a partition that is NOT a constraint but is not arbitrary either.
    deg = {}
    for f in gi.facts:
        deg[f[0]] = deg.get(f[0], 0) + 1; deg[f[2]] = deg.get(f[2], 0) + 1
    inv_by_label["DEGREE"] = set(sorted(pool, key=lambda e: (-deg.get(e, 0), e))[:k_all]); subsets["DEGREE"] = set()
    from .symbolic import candidate_scores
    print("[shape-subsets] stage 3/5: subsets, placebo and degree partitions built", file=sys.stderr, flush=True)
    cache, rows, rr9, rr11, sc9 = {}, [], {}, {}, {}
    for label, S in subsets.items():
        inv = inv_by_label[label]
        print("[shape-subsets] stage 4/5: subset %s (%d invalid entities)" % (label, len(inv)), file=sys.stderr, flush=True)
        R = copca_stats(gi, rules, inv, cache=cache)
        pol = {n: p for n, p in standard_policies(R, a.tau, a.smooth_k).items() if n.startswith(("P1 ", "P9 ", "P11 "))}
        der_l = Deriver(gi, R)
        T, rk = evaluate(Q, der_l, pol, inv, reference=next(n for n in pol if n.startswith("P1 ")), boot=a.boot, seed=a.seed, return_ranks=True)
        p9pol = next(v for n, v in pol.items() if n.startswith("P9 "))
        sc9[label] = [candidate_scores(der_l(q.topic, q.relation), p9pol, q.topic in inv, set(gi.sp[(q.topic, q.relation)]) | (set(q.gold) - {q.hard})) for q in Q]
        r9 = T[T.policy.str.startswith("P9 ")].iloc[0]
        rr9[label] = np.array([0.0 if r is None else 1.0 / r for r in rk[next(n for n in rk if n.startswith("P9 "))]])
        rr11[label] = np.array([0.0 if r is None else 1.0 / r for r in rk[next(n for n in rk if n.startswith("P11 "))]])     # shrunk conditional: variance-controlled
        rows.append({"subset": label, "shapes": ",".join(sorted(S)) or "-", "invalid_entities": len(inv), "topic_invalid_share": round(sum(q.topic in inv for q in Q) / len(Q), 4),
                     "P1_MRR": round(float(T[T.policy.str.startswith("P1 ")].MRR.iloc[0]), 4), "P9_MRR": round(float(r9.MRR), 4), "dMRR_P9_minus_P1": round(float(r9.dMRR_vs_ref), 4),
                     "ci_lo": round(float(r9.dMRR_ci_lo), 4), "ci_hi": round(float(r9.dMRR_ci_hi), 4), "queries_2plus_candidates": int(r9.queries_multi_candidate),
                     "ranks_changed": int(r9.queries_rank_changed_vs_ref), "top1_changed": int(r9.queries_top1_changed_vs_ref)})
    from .stats import paired_bootstrap
    print("[shape-subsets] stage 5/5: contrasts and exposure counters", file=sys.stderr, flush=True)
    for r in rows:        # contribution of the partition itself: vs NONE (reliability only), vs PLACEBO1 (random partition of the same size), same questions, paired
        m, lo, hi = paired_bootstrap(rr9[r["subset"]] - rr9["NONE"], 5000, a.seed)
        r.update({"dMRR_vs_NONE": round(m, 4), "vs_NONE_ci_lo": round(lo, 4), "vs_NONE_ci_hi": round(hi, 4)})
        m, lo, hi = paired_bootstrap(rr9[r["subset"]] - rr9["PLACEBO1"], 5000, a.seed)
        r.update({"dMRR_vs_PLACEBO1": round(m, 4), "vs_PLACEBO1_ci_lo": round(lo, 4), "vs_PLACEBO1_ci_hi": round(hi, 4)})
        # EXPOSURE: how many queries could the partition affect at all?  (an effect of exactly 0.0000 means either 'inert partition' or 'no exposed query': these counters tell which)
        lab = r["subset"]
        inv_l = inv_by_label[lab]
        r["queries_with_invalid_topic"] = int(sum(q.topic in inv_l for q in Q))
        r["queries_invalid_topic_and_2plus_cand"] = int(sum((q.topic in inv_l) and len(c) >= 2 for q, c in zip(Q, sc9[lab])))
        r["queries_P9_score_changed_vs_NONE"] = int(sum(any(abs(c.get(y, 0.0) - sc9["NONE"][k].get(y, 0.0)) > 1e-12 for y in set(c) | set(sc9["NONE"][k])) for k, c in enumerate(sc9[lab])))
        r["queries_P9_rank_changed_vs_NONE"] = int(sum(1 for u, v in zip(rr9[lab], rr9["NONE"]) if abs(u - v) > 1e-12))
        # WHY do scores change without ranks changing?  Among queries with >= 2 candidates whose scores changed vs NONE:
        #   A = every candidate is shifted by the SAME amount (the partition is a constant offset: no differential signal),
        #   B = the shifts DIFFER between candidates but the order is unchanged (a signal too weak to reorder),
        #   C = the order of the candidates changed.
        def order(sc): return [c for c, _ in sorted(sc.items(), key=lambda kv: (-kv[1], str(kv[0])))]
        nA = nB = nC = 0
        for k, (c, c0) in enumerate(zip(sc9[lab], sc9["NONE"])):
            if len(c) < 2 or set(c) != set(c0): continue
            sh = [round(c[y] - c0[y], 12) for y in c]
            if all(abs(x) < 1e-12 for x in sh): continue
            if order(c) != order(c0) or any(abs(c[y] - c[z]) < 1e-12 and abs(c0[y] - c0[z]) >= 1e-12 for y in c for z in c if y < z) or any(abs(c0[y] - c0[z]) < 1e-12 and abs(c[y] - c[z]) >= 1e-12 for y in c for z in c if y < z): nC += 1
            elif len(set(sh)) == 1: nA += 1
            else: nB += 1
        r["multi_cand_score_changed__A_same_shift"] = nA; r["multi_cand_score_changed__B_diff_shift_same_order"] = nB; r["multi_cand_score_changed__C_order_or_ties_changed"] = nC
        m, lo, hi = paired_bootstrap(rr11[r["subset"]] - rr11["NONE"], 5000, a.seed)          # same contrast with the SHRUNK conditional score (k = smooth_k): is the harm a variance effect?
        r.update({"P11_shrunk_vs_NONE": round(m, 4), "P11_ci_lo": round(lo, 4), "P11_ci_hi": round(hi, 4)})
    T = pd.DataFrame(rows); Path(a.out).mkdir(parents=True, exist_ok=True); T.to_csv(Path(a.out) / "SHAPE_SUBSETS_P9.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 50); print(T.to_string(index=False))


def cmd_estimator_decomposition(a):
    """Which part of the CoPCA estimator produces the gain of P9 over P1?  Same pool of rules (PCA >= tau) and the same inference-time rule, ONLY the score changes:
        P1   AMIE PCA: pair counts, anchored on the rule's FUNCTIONAL variable
        P1s  pair counts, anchored on the HEAD SUBJECT for every rule (CoPCA's anchor)                      -> P1s - P1  = effect of the ANCHOR
        P9N  distinct anchor ENTITIES instead of pairs, head-subject anchor, empty partition (no constraint) -> P9N - P1s = effect of the COUNTING UNIT
    All three on G_I (leak-free).  P9N is exactly P9 with an empty partition."""
    from .rules import copca_stats
    from .stats import paired_bootstrap
    from .symbolic import Deriver, Policy, evaluate
    a.disambiguate = not a.merge_local_names
    gc, rules, Q = _load(a)
    gi = gc.without({q.head for q in Q})
    R = copca_stats(gi, rules, set())                        # empty partition: pv = distinct supporting entities / distinct PCA-body entities
    sel = np.array([r.pca >= a.tau for r in R])
    pol = {"P1": Policy("P1 AMIE PCA (pairs, functional anchor)", sel, np.array([r.pca for r in R])),
           "P1s": Policy("P1s pair counts, head-subject anchor", sel, np.array([r.pca_subj for r in R])),
           "P9N": Policy("P9N distinct entities, head-subject anchor, empty partition", sel, (np.array([r.pv for r in R]), np.array([r.pi for r in R])))}
    T, rk = evaluate(Q, Deriver(gi, R), {v.name: v for v in pol.values()}, set(), reference=pol["P1"].name, boot=a.boot, seed=a.seed, return_ranks=True)
    rr = {k: np.array([0.0 if r is None else 1.0 / r for r in rk[v.name]]) for k, v in pol.items()}
    rows = []
    for k, v in pol.items():
        row = T[T.policy == v.name].iloc[0]
        rows.append({"estimator": v.name, "MRR": round(float(row.MRR), 4), "queries_2plus_candidates": int(row.queries_multi_candidate), "ranks_changed_vs_P1": int(row.queries_rank_changed_vs_ref)})
    for lab, x, y in (("anchor effect  P1s - P1", "P1s", "P1"), ("counting unit  P9N - P1s", "P9N", "P1s"), ("total          P9N - P1", "P9N", "P1")):
        m, lo, hi = paired_bootstrap(rr[x] - rr[y], 5000, a.seed)
        rows.append({"estimator": lab, "MRR": round(m, 4), "queries_2plus_candidates": "", "ranks_changed_vs_P1": f"[{lo:+.4f}, {hi:+.4f}]"})
    D = pd.DataFrame(rows); Path(a.out).mkdir(parents=True, exist_ok=True); D.to_csv(Path(a.out) / "ESTIMATOR_DECOMPOSITION.csv", index=False)
    pd.set_option("display.width", 220); pd.set_option("display.max_colwidth", 70); print(D.to_string(index=False))


def cmd_latency(a):
    """Real latency of the constraint machinery on a real graph: full validation of all shapes (SPARQL) and the differential check of ONE candidate (delta rule)."""
    import time
    from .constraints import make_negatives
    a.disambiguate = not a.merge_local_names
    gc, rules, Q = _load(a)
    t0 = time.perf_counter(); au = _shapes(a, gc, Q); t_build = time.perf_counter() - t0
    t0 = time.perf_counter(); base = au.violations(); t_full = time.perf_counter() - t0
    heads = [q.head for q in Q]
    neg = make_negatives(gc, heads, 3, a.seed)
    rels = {r for rr_ in au.patterns.values() for _, r, _ in rr_}
    def timed(F):
        out = []
        for f in F:
            t0 = time.perf_counter(); au.status(f); out.append((time.perf_counter() - t0) * 1000)
        return np.array(out)
    ms_rel = timed([f for f in heads + neg if f[1] in rels]); ms_all = timed(heads + neg)
    q = lambda x, p: float(np.percentile(x, p)) if len(x) else float("nan")
    D = pd.DataFrame([{"triples": len(gc.facts), "shapes": len(au.queries), "load_and_build_s": round(t_build, 2), "full_validation_s": round(t_full, 2), "violations_found": len(base),
                       "delta_candidates_on_shape_relations": len(ms_rel), "delta_ms_median_shape_relations": round(q(ms_rel, 50), 2), "delta_ms_p95_shape_relations": round(q(ms_rel, 95), 2),
                       "delta_candidates_all": len(ms_all), "delta_ms_median_all": round(q(ms_all, 50), 2), "delta_ms_p95_all": round(q(ms_all, 95), 2)}])
    Path(a.out).mkdir(parents=True, exist_ok=True); D.to_csv(Path(a.out) / "LATENCY.csv", index=False); print(D.T.to_string(header=False))


def cmd_delta_rerank(a):
    """The test the shape audit actually supports: DIFFERENTIAL validation at the CANDIDATE level.  For every candidate (topic, relation, c) of P1 the delta check tells whether adding it creates a violation of a
    shape of the subset S.  Two interventions on the P1 ranking: GATE (flagged candidates removed) and DEMOTE (flagged candidates ranked last).  Reports the effect on MRR (paired bootstrap), how many queries have a
    flagged candidate, and the precision of the flag: P(candidate is the hard answer | flagged) against P(... | not flagged)."""
    from .rules import copca_stats
    from .stats import paired_bootstrap
    from .symbolic import Deriver, candidate_scores, rank_of, standard_policies
    a.disambiguate = not a.merge_local_names
    gc, rules, Q = _load(a)
    gi = gc.without({q.head for q in Q})
    au = _shapes(a, gc, Q)
    names = sorted(au.queries)
    subsets = {"ALL": set(names)}
    for spec in a.subset:
        label, lst = spec.split(":", 1); subsets[label] = set(lst.split(","))
    p1 = next(v for n, v in standard_policies(rules, a.tau, a.smooth_k).items() if n.startswith("P1 "))
    der = Deriver(gi, rules)
    base = []
    cands = []
    for q in Q:
        known = set(gi.sp[(q.topic, q.relation)]) | (set(q.gold) - {q.hard})
        sc = candidate_scores(der(q.topic, q.relation), p1, False, known); cands.append(sc)
        base.append(rank_of(sc, q.hard))
    status = {}
    rr = lambda r: 0.0 if r is None else 1.0 / r
    rows = []
    for label, S in subsets.items():
        flagged_q = flagged_c = hard_flag = nonhard_flag = hard_unflag = nonhard_unflag = 0
        gate, dem, pro = [], [], []
        for q, sc, b in zip(Q, cands, base):
            F = set()
            for c in sc:
                k = (q.topic, q.relation, c)
                if k not in status:
                    status[k] = {sh for sh, _ in au.status(k)["new"]}
                if status[k] & S:
                    F.add(c)
            flagged_q += bool(F); flagged_c += len(F)
            for c in sc:
                ish = c == q.hard
                if c in F: hard_flag += ish; nonhard_flag += not ish
                else: hard_unflag += ish; nonhard_unflag += not ish
            gate.append(rank_of({c: v for c, v in sc.items() if c not in F}, q.hard))
            dem.append(rank_of({c: (v - 1e6 if c in F else v) for c, v in sc.items()}, q.hard))
            pro.append(rank_of({c: (v + 1e6 if c in F else v) for c, v in sc.items()}, q.hard))        # PROMOTE: a flagged candidate is read as CORROBORATED (polarity-corrected use of an inverted shape)
        row = {"subset": label, "shapes": ",".join(sorted(S)), "queries": len(Q), "queries_with_a_flagged_candidate": flagged_q, "flagged_candidates": flagged_c,
               "P_hard_given_flagged": round(hard_flag / max(hard_flag + nonhard_flag, 1), 4), "P_hard_given_not_flagged": round(hard_unflag / max(hard_unflag + nonhard_unflag, 1), 4),
               "MRR_P1": round(float(np.mean([rr(r) for r in base])), 4)}
        for nm, rk in (("gate", gate), ("demote", dem), ("promote", pro)):
            d = np.array([rr(x) - rr(y) for x, y in zip(rk, base)]); m, lo, hi = paired_bootstrap(d, 5000, a.seed)
            row.update({f"dMRR_{nm}": round(m, 4), f"{nm}_ci_lo": round(lo, 4), f"{nm}_ci_hi": round(hi, 4), f"queries_rank_changed_{nm}": int(sum(1 for x, y in zip(rk, base) if rr(x) != rr(y)))})
        rows.append(row)
    T = pd.DataFrame(rows); Path(a.out).mkdir(parents=True, exist_ok=True); T.to_csv(Path(a.out) / "DELTA_RERANK.csv", index=False)
    pd.set_option("display.width", 250); pd.set_option("display.max_colwidth", 40); print(T.T.to_string(header=False))


def cmd_fusion_probe(a):
    """Does the constraint signal add INFORMATION that a hand-made fusion cannot use?  A learned fusion (logistic regression, 5-fold cross-validation GROUPED BY QUESTION) predicts whether a candidate is the hidden
    answer from rule features (best PCA, number of rules, best-rule size) plus ONE extra feature set, all computed on G_I (LEAK-FREE: no statistic is read from the complete graph):
        + P9(real)     : CoPCA conditional score and the validity of the topic, with the real partition
        + P9(NONE)     : the same score with an EMPTY partition (the estimator alone, no constraint)
        + P9(placebo)  : the same with a RANDOM partition of the same size
        + DeltaSHACL   : the candidate's addition creates a violation
    Contrasts: real - NONE (what validity adds beyond the estimator) and real - placebo, paired bootstrap over questions."""
    import random
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import roc_auc_score
    from sklearn.model_selection import GroupKFold
    from sklearn.pipeline import make_pipeline
    from sklearn.preprocessing import StandardScaler
    from .rules import copca_stats
    from .stats import paired_bootstrap, sign_flip_p
    from .symbolic import Deriver, candidate_scores, rank_of, standard_policies
    a.disambiguate = not a.merge_local_names
    gc, rules, Q = _load(a)
    gi = gc.without({q.head for q in Q})
    au = _shapes(a, gc, Q)
    inv = au.violating_entities()
    tg = [t for t in au.shape_targets.values() if t is not None]
    pool = sorted(set().union(*tg)) if tg else sorted({x for f in gi.facts for x in (f[0], f[2])})
    parts = {"real": inv, "none": set(), "placebo": set(random.Random(f"{a.seed}-fp").sample(pool, min(len(inv), len(pool))))}
    cache = {}
    R = {k: copca_stats(gi, rules, v, cache=cache) for k, v in parts.items()}                  # statistics recomputed on G_I: no leak
    P = {k: standard_policies(R[k], a.tau, a.smooth_k) for k in R}
    p1 = next(v for n, v in P["real"].items() if n.startswith("P1 "))
    p9 = {k: next(v for n, v in P[k].items() if n.startswith("P9 ")) for k in R}
    der = Deriver(gi, R["real"]); sel = [r.pca >= a.tau for r in R["real"]]
    rows = []
    for k, q in enumerate(Q):
        known = set(gi.sp[(q.topic, q.relation)]) | (set(q.gold) - {q.hard})
        dv = der(q.topic, q.relation); s1 = candidate_scores(dv, p1, False, known)
        sc = {kk: candidate_scores(dv, p9[kk], q.topic in parts[kk], known) for kk in parts}
        for c in s1:
            used = [i for i in dv if sel[i] and c in dv[i]]
            best = max(used, key=lambda i: R["real"][i].pca) if used else None
            rows.append(dict(q=k, c=c, y=int(c == q.hard), pca=s1[c], n_rules=len(used), body=len(R["real"][best].body) if best is not None else 0, trivial=int(best is not None and len(R["real"][best].body) == 1),
                             p9_real=sc["real"].get(c, 0.0), inv_real=int(q.topic in parts["real"]), p9_none=sc["none"].get(c, 0.0),
                             p9_placebo=sc["placebo"].get(c, 0.0), inv_placebo=int(q.topic in parts["placebo"]), flag=int(bool(au.status((q.topic, q.relation, c))["new"]))))
    D = pd.DataFrame(rows)
    # ABLATION LADDER (each rung adds ONE family of features to the previous one; contrasts are paired on questions)
    F = {"F0 PCA alone": ["pca"],
         "F1 + CoPCA estimator (empty partition)": ["pca", "p9_none"],
         "F2 + rule size and type": ["pca", "p9_none", "body", "trivial"],
         "F3 + number of rules (proofs)": ["pca", "p9_none", "body", "trivial", "n_rules"]}
    f3 = F["F3 + number of rules (proofs)"]
    F["F4 F3 + validity (real partition)"] = f3 + ["p9_real", "inv_real"]
    F["F4p F3 + validity (PLACEBO partition)"] = f3 + ["p9_placebo", "inv_placebo"]
    F["F5 F3 + DeltaSHACL flag"] = f3 + ["flag"]
    F["F6 F3 + validity + DeltaSHACL"] = f3 + ["p9_real", "inv_real", "flag"]
    out_rr, aucs = {}, {}
    gkf = GroupKFold(n_splits=min(5, D.q.nunique()))
    for name, cols in F.items():
        oof = np.zeros(len(D))
        for tr, te in gkf.split(D, D.y, D.q):
            m = make_pipeline(StandardScaler(), LogisticRegression(max_iter=2000, class_weight="balanced")); m.fit(D.iloc[tr][cols], D.y.iloc[tr]); oof[te] = m.predict_proba(D.iloc[te][cols])[:, 1]
        D["_p"] = oof; aucs[name] = roc_auc_score(D.y, oof) if D.y.nunique() > 1 else float("nan")
        rr = []
        for k, q in enumerate(Q):
            g = D[D.q == k]; r = rank_of(dict(zip(g.c, g._p)), q.hard) if len(g) else None; rr.append(0.0 if r is None else 1.0 / r)
        out_rr[name] = np.array(rr)
    p1rr = np.array([0.0 if (r := rank_of(candidate_scores(der(q.topic, q.relation), p1, False, set(gi.sp[(q.topic, q.relation)]) | (set(q.gold) - {q.hard})), q.hard)) is None else 1.0 / r for q in Q])
    def contrast(x, y):
        d = x - y
        if not np.any(d != 0): return (0.0, 0.0, 0.0, 1.0)
        return (*paired_bootstrap(d, 5000, a.seed), sign_flip_p(d, 20000, a.seed))
    rows2 = [{"rung": "P1 hand-made PCA on G_I", "AUC": "", "MRR": round(float(p1rr.mean()), 4), "contrast": "", "d": "", "ci": "", "p": ""}]
    prev = None
    for name, rr in out_rr.items():
        row = {"rung": name, "AUC": round(aucs[name], 4), "MRR": round(float(rr.mean()), 4), "contrast": "", "d": "", "ci": "", "p": ""}
        rows2.append(row)
    names = list(out_rr)
    pairs = [("F0 vs P1 (sanity: same information)", names[0], None), ("F1 - F0  CoPCA estimator", names[1], names[0]), ("F2 - F1  rule size and type", names[2], names[1]), ("F3 - F2  number of rules", names[3], names[2]),
             ("F4 - F3  VALIDITY beyond the rungs below", names[4], names[3]), ("F4 - F4p  validity beyond a PLACEBO partition", names[4], names[5]), ("F5 - F3  DeltaSHACL", names[6], names[3]),
             ("F6 - F3  validity + DeltaSHACL", names[7], names[3]), ("F3 - P1  the whole learned fusion of RULE features", names[3], None)]
    for lab, x, y in pairs:
        m, lo, hi, pv = contrast(out_rr[x], p1rr if y is None else out_rr[y]); rows2.append({"rung": "", "AUC": "", "MRR": "", "contrast": lab, "d": round(m, 4), "ci": f"[{lo:+.4f}, {hi:+.4f}]", "ci_lo": round(lo, 5), "ci_hi": round(hi, 5), "p": round(pv, 5)})
    T = pd.DataFrame(rows2); Path(a.out).mkdir(parents=True, exist_ok=True); T.to_csv(Path(a.out) / "FUSION_PROBE.csv", index=False)
    (Path(a.out) / "FUSION_META.json").write_text(json.dumps({"seed": a.seed, "n_questions": len(Q), "n_candidates": int(len(D)), "tau": a.tau, "smooth_k": a.smooth_k, "kg": Path(a.kg).name,
                                                               "sampling": "questions" if getattr(a, "questions", None) else "random-heldout"}, indent=1))
    pd.set_option("display.width", 220); pd.set_option("display.max_colwidth", 70)
    print(f"{len(Q)} questions, {len(D)} candidates ({int(D.y.sum())} hidden answers), {int(D.flag.sum())} flagged by DeltaSHACL, {int(D.inv_real.sum())} candidates with an invalid topic"); print(T.to_string(index=False))


def cmd_evidence_equivalence(a):
    """Gate G-a: is the evidence generator of the RAG experiment EQUIVALENT to the one that produced the recorded v20 E2 contexts?  Everything is compared, nothing assumed:
      1. rules (same count, same texts in the same order, same PCA confidence, same pool at PCA >= 0.4)
      2. data (complete graph, removed test heads, incomplete graph, frozen groundings)
      3. candidates regenerated for every question in several modes, against EVERY recorded cell: ordered list, set, extra / missing candidates, rule id / PCA / proof count field by field,
         presence of the answer entity among the candidates
      4. determinism: the same data and rules under K random orderings of the fact index (the v20 generator truncates joins at 20 results, in index order)."""
    import glob, random
    from .evidence import (build_indexes, canonical_fact, load_groundings, ns_retrieve_like, rules_by_head_relation)
    from .kg import read_triples
    from .rules import load_rules
    art = Path(a.artifacts); name = a.name
    Q = json.load(open(art / "test_questions.json", encoding="utf-8"))
    G = read_triples(a.kg); R = load_rules(a.e8)
    A = pd.read_csv(art / "rules_copca_original_audit.csv")
    norm = lambda t: " ".join(str(t).split())
    txt_ns = [norm(" ".join(" ".join(x) for x in r.body) + " => " + " ".join(r.head)) for r in R]
    out = {"kg": name, "rules": {"v20": len(A), "nsrag": len(R), "same_texts_same_order": [norm(t) for t in A.text] == txt_ns,
                                 "max_abs_pca_difference": float(np.abs(np.array([r.pca for r in R]) - A.pca_confidence.astype(float).values).max()) if len(A) == len(R) else None,
                                 "pool_v20": int((A.pca_confidence.astype(float) >= a.tau).sum()), "pool_nsrag": int(sum(r.pca >= a.tau for r in R))}}
    removed = {canonical_fact(q["head"]) for q in Q}
    complete = {canonical_fact(f) for f in G}; incomplete = complete - removed
    GR = load_groundings(str(art / "groundings_E2.json")); out["data"] = {"complete_graph": len(complete), "removed_test_heads": len(removed), "removed_found_in_complete": len(removed & complete), "incomplete_graph": len(incomplete),
                                                                         "groundings": len(GR), "rules_in_groundings": len({g["rule_id"] for g in GR}), "groundings_with_head_in_complete": round(sum(g["head"] in complete for g in GR) / max(len(GR), 1), 4)}
    rbr = rules_by_head_relation(R, a.tau); base = sorted(incomplete); idx = build_indexes(base)
    # the recorded v20 evidence, every cell
    rec = {}
    for f in sorted(glob.glob(f"{a.checkpoints}/*/{name}/*/E2_*.jsonl")):
        cell = "/".join(f.split("/")[-4:-2][::-1][::-1]) if False else f.split("/")[-4] + "/" + f.split("/")[-2]
        for line in open(f, encoding="utf-8"):
            r = json.loads(line); rec.setdefault(r["question_id"], {})[cell] = [(canonical_fact(x["fact"]), x["rule_id"], round(float(x["pca_confidence"]), 9), int(x["proof_count"])) for x in (r.get("inference_records") or [])]
    cells = sorted({c for d in rec.values() for c in d}); out["v20_records"] = {"cells": len(cells), "questions": len(rec)}
    out["v20_records"]["questions_with_identical_evidence_in_all_cells"] = int(sum(len({tuple(v) for v in d.values()}) == 1 for d in rec.values()))
    ans = lambda heads, q: any(q["hard_answer"] in (h[0], h[2]) for h in heads)
    ref = {q["question_id"]: [t[0] for t in next(iter(rec[q["question_id"]].values()))] for q in Q if q["question_id"] in rec}
    out["v20_answer_entity_in_a_candidate"] = int(sum(ans(ref[q["question_id"]], q) for q in Q if q["question_id"] in ref))
    modes = {}
    for cap in a.caps:
        mine = {q["question_id"]: ns_retrieve_like(q["topic_entity"], incomplete, idx, GR, rbr, q["relation"], removed, max_proofs=cap) for q in Q if q["question_id"] in rec}
        heads = {k: [c["head"] for c in v] for k, v in mine.items()}
        fld = {"rule_id": [0, 0], "pca_confidence": [0, 0], "proof_count": [0, 0]}
        for qid, v in mine.items():
            for cellv in rec[qid].values():
                for x, c in zip(cellv, v):
                    for k, ok in (("rule_id", x[1] == c["rule_id"]), ("pca_confidence", abs(x[2] - round(c["pca_confidence"], 9)) < 1e-9), ("proof_count", x[3] == c["proof_count"])):
                        fld[k][0] += int(ok); fld[k][1] += 1
        modes[f"sorted_index_cap_{cap}"] = {"ordered_list_identical": int(sum(heads[k] == ref[k] for k in heads)), "set_identical": int(sum(set(heads[k]) == set(ref[k]) for k in heads)),
                                           "questions_with_extra_candidates": int(sum(len(set(heads[k]) - set(ref[k])) > 0 for k in heads)), "extra_candidates_total": int(sum(len(set(heads[k]) - set(ref[k])) for k in heads)),
                                           "questions_with_missing_candidates": int(sum(len(set(ref[k]) - set(heads[k])) > 0 for k in heads)),
                                           "answer_entity_in_a_candidate": int(sum(ans(heads[q["question_id"]], q) for q in Q if q["question_id"] in heads)),
                                           "field_identical_share": {k: round(v[0] / max(v[1], 1), 4) for k, v in fld.items()}, "questions": len(heads)}
    out["modes_against_v20"] = modes
    # determinism audit: random index orderings
    sets, pcs = {}, {}
    for k in range(a.orderings):
        o = list(base); random.Random(k).shuffle(o); ix = build_indexes(o)
        for q in Q:
            m = ns_retrieve_like(q["topic_entity"], incomplete, ix, GR, rbr, q["relation"], removed)
            sets.setdefault(q["question_id"], set()).add(tuple(c["head"] for c in m)); pcs.setdefault(q["question_id"], set()).add(tuple(c["proof_count"] for c in m))
    # EXPLAIN every question whose candidates differ from the recorded v20 evidence: is the difference caused by the order-dependent truncation of joins (20 results)?
    if a.explain:
        diff_q = [q for q in Q if q["question_id"] in rec and [c["head"] for c in ns_retrieve_like(q["topic_entity"], incomplete, idx, GR, rbr, q["relation"], removed, max_proofs=20)] != ref[q["question_id"]]]
        expl = {q["question_id"]: {"relation": q["relation"], "v20": [list(h) for h in ref[q["question_id"]]], "sorted_cap20": [list(c["head"]) for c in ns_retrieve_like(q["topic_entity"], incomplete, idx, GR, rbr, q["relation"], removed, max_proofs=20)],
                                   "orderings": a.explain, "v20_list_reproduced_in": 0, "extra_present_cap20": {}, "extra_present_cap2000": {}} for q in diff_q}
        for k in range(a.explain):
            o = list(base); random.Random(1000 + k).shuffle(o); ix = build_indexes(o)
            for q in diff_q:
                e = expl[q["question_id"]]
                m20 = [c["head"] for c in ns_retrieve_like(q["topic_entity"], incomplete, ix, GR, rbr, q["relation"], removed, max_proofs=20)]
                m2k = [c["head"] for c in ns_retrieve_like(q["topic_entity"], incomplete, ix, GR, rbr, q["relation"], removed, max_proofs=2000)]
                e["v20_list_reproduced_in"] += int(m20 == ref[q["question_id"]])
                for h in set(map(tuple, e["sorted_cap20"])) - set(ref[q["question_id"]]):
                    e["extra_present_cap20"][str(h)] = e["extra_present_cap20"].get(str(h), 0) + int(h in m20); e["extra_present_cap2000"][str(h)] = e["extra_present_cap2000"].get(str(h), 0) + int(h in m2k)
        out["explain_differences_with_v20"] = expl
    out["determinism_audit"] = {"random_orderings": a.orderings, "questions": len(sets), "candidate_list_stable_for": int(sum(len(v) == 1 for v in sets.values())),
                                "proof_count_stable_for": int(sum(len(v) == 1 for v in pcs.values()))}
    Path(a.out).mkdir(parents=True, exist_ok=True); (Path(a.out) / "EQUIVALENCE_REPORT.json").write_text(json.dumps(out, indent=1))
    print(json.dumps(out, indent=1))


def cmd_controls_audit(a):
    """Gate G-b: audit of the masking (pseudonyms) and of the context placebo on the REAL questions and contexts recorded by v20 (declared and inferred facts).
    With --donors-from-groundings N, the placebo draws on the candidate evidence of N extra topics generated OFFLINE by the evidence generator (no LLM call), which keeps 'same relation' satisfiable."""
    import glob
    from .controls import EntityMasker, audit_controls, make_placebo
    from .evidence import build_indexes, canonical_fact, load_groundings, ns_retrieve_like, rules_by_head_relation
    art = Path(a.artifacts); name = a.name
    Q = json.load(open(art / "test_questions.json", encoding="utf-8")); questions = {q["question_id"]: {"question": q["question"], "answer": q["hard_answer"], "topic": q["topic_entity"]} for q in Q}
    rel_of = {q["question_id"]: q["relation"] for q in Q}
    ref = {}
    f0 = sorted(glob.glob(f"{a.checkpoints}/*/{name}/*/E2_*.jsonl"))[0]
    for line in open(f0, encoding="utf-8"):
        r = json.loads(line); qid = r["question_id"]
        decl = [tuple(f) for f, l in r["context_facts"] if l == "DECLARED"]
        inf = [(tuple(canonical_fact(x["fact"])), "INFERRED(conf=%.2f)" % float(x["pca_confidence"])) for x in (r.get("inference_records") or [])]
        ref[qid] = {"relation": rel_of[qid], "topic": questions[qid]["topic"], "answer": questions[qid]["answer"], "declared": decl, "inferred": inf}
    ctx_n1, ctx_g1 = {}, {}
    for line in open(f0, encoding="utf-8"):
        r = json.loads(line); ctx_n1[r["question_id"]] = [(tuple(f), l) for f, l in r["context_facts"]]
    f1 = f0.replace("/E2_", "/E1_").replace("E1_incomplete_NS", "E1_incomplete_baseline")
    e1 = sorted(glob.glob(str(Path(f0).parent / "E1_*.jsonl")))
    if e1:
        for line in open(e1[0], encoding="utf-8"):
            r = json.loads(line); ctx_g1[r["question_id"]] = [(tuple(f), l) for f, l in r["context_facts"]]
    G = None
    if a.kg:
        from .kg import read_triples
        G = [canonical_fact(f) for f in read_triples(a.kg)]
        masker = EntityMasker.from_graph(G, extra=[v for q in questions.values() for v in (q["topic"], q["answer"])], salt=a.salt); universe = "complete graph (entities / values / relations distinguished by structure)"
    else:
        facts = [f for r in ref.values() for f in r["declared"] + [x for x, _ in r["inferred"]]]
        rels = {f[1] for f in facts}
        masker = EntityMasker(({x for f in facts for x in (f[0], f[2])} | {v for q in questions.values() for v in (q["topic"], q["answer"])}) - rels, salt=a.salt); universe = "entities seen in the recorded contexts (no graph file given)"
    donors, n_donors = None, 0
    if a.donors_from_groundings and G is not None:
        from .rules import load_rules
        removed = {canonical_fact(q["head"]) for q in Q}; incomplete = set(G) - removed; idx = build_indexes(sorted(incomplete))
        rbr = rules_by_head_relation(load_rules(a.e8), 0.4); GR = load_groundings(str(art / "groundings_E2.json"))
        topics = sorted({(g["head"][0], g["head"][1]) for g in GR}, key=lambda t: hashlib.sha256(f"{a.seed}|{t}".encode()).hexdigest())[: a.donors_from_groundings]
        donors = {}
        for t, rel in topics:
            inf = ns_retrieve_like(t, incomplete, idx, GR, rbr, rel, removed)
            if inf:
                donors[f"{t}|{rel}"] = {"relation": rel, "topic": t, "answer": "", "declared": [], "inferred": [(tuple(c["head"]), "INFERRED(conf=%.2f)" % c["pca_confidence"]) for c in inf]}
        n_donors = len(donors)
    placebo, rows = make_placebo(ref, seed=a.seed, donor_records=donors)
    from .controls import audit_prompts, make_swapped_placebo
    swapped = swap_rows = None
    if G is not None:
        from .controls import build_truth_index
        obj_by_rel, true_objs = build_truth_index(G)
        swapped, swap_rows = make_swapped_placebo(ref, obj_by_rel, true_objs, seed=a.seed)
    pl_level = audit_prompts(ctx_g1, ctx_n1, placebo, masker, questions, swapped=swapped)
    out = audit_controls(ref, masker, placebo, rows, questions, donor_records=donors); out["kg"] = name; out["entity_universe"] = universe; out["salt"] = a.salt; out["seed"] = a.seed; out["extra_donor_topics_with_candidates"] = n_donors
    out["value_answer_questions"] = [{"qid": k, "relation": rel_of[k], "answer": v["answer"]} for k, v in questions.items() if v["answer"] in masker.literals][:60]
    out["prompt_level"] = {k: v for k, v in pl_level.items() if k != "examples"}
    if swapped is not None:
        rep = [q for q in swapped if len({f[2] for f, _ in ref[q]["inferred"]}) < len(ref[q]["inferred"])]
        same_pat = lambda q: [[i for i, (f, _) in enumerate(ref[q]["inferred"]) if f[2] == o] for o in dict.fromkeys(f[2] for f, _ in ref[q]["inferred"])] == [[i for i, (f, _) in enumerate(swapped[q]) if f[2] == o] for o in dict.fromkeys(f[2] for f, _ in swapped[q])]
        out["placebo_same_subject_swapped_object"] = {"questions_where_a_real_object_repeats": len(rep), "of_which_the_repetition_pattern_is_preserved_by_PS": sum(same_pat(q) for q in rep), "built": len(swapped), "excluded": sum(x["status"].startswith("EXCLUDED") for x in swap_rows), "with_a_real_candidate": sum(x["n_real"] > 0 for x in swap_rows),
                                                      "facts_whose_subject_is_the_question_topic": f"{pl_level['ps_facts_about_the_question_topic']} / {pl_level['ps_facts']}"}
    Path(a.out).mkdir(parents=True, exist_ok=True); (Path(a.out) / "CONTROLS_AUDIT.json").write_text(json.dumps(out, indent=1, default=str))
    (Path(a.out) / "CONTROLS_PROMPTS_EXAMPLE.txt").write_text("\n\n".join(f"########## question {e['qid']}\n" + "\n\n".join(f"---------- {a_} (final masked prompt)\n{e['prompt_' + a_]}" for a_ in ("G1", "N1", "PL", "PS") if 'prompt_' + a_ in e) for e in pl_level["examples"]))
    ex = [{"qid": q, "question": questions[q]["question"], "question_masked": masker.mask_question(questions[q]["question"], [questions[q]["topic"], questions[q]["answer"]]), "answer": questions[q]["answer"], "answer_masked": masker.pseudonym(questions[q]["answer"]),
           "real_inferred": [(f, l) for f, l in ref[q]["inferred"]], "placebo_inferred": placebo.get(q, [])} for q in list(placebo)[:5]]
    (Path(a.out) / "CONTROLS_EXAMPLES.json").write_text(json.dumps(ex, indent=1, default=str)); pd.DataFrame(rows).to_csv(Path(a.out) / "PLACEBO_ROWS.csv", index=False)
    print(json.dumps(out, indent=1, default=str))


def cmd_make_questions(a):
    """Gate G-c: reproduce the campaign's question construction, check it against the recorded test set, and build the BRINK-LIKE extension (never presented as an official BRINK benchmark)."""
    import ast as _ast
    from collections import Counter as _C
    from .benchmark import eligible_pool, extension, split_pool
    from .controls import value_relations
    from .evidence import build_indexes, canonical_fact, load_groundings, ns_retrieve_like, rules_by_head_relation
    from .kg import read_triples
    from .rules import load_rules
    art = Path(a.artifacts); name = a.name
    GR = load_groundings(str(art / "groundings_E2.json")); G = [canonical_fact(f) for f in read_triples(a.kg)]; complete = set(G)
    pool = eligible_pool(GR, complete); sp = split_pool(pool)
    heads = lambda df: [tuple(_ast.literal_eval(h) if isinstance(h, str) else h) for h in df["head_canon"]]
    rec = {k: heads(pd.read_csv(art / f"{k}_facts.csv")) for k in ("train", "validation", "test")}
    reproduces = {k: heads(sp[k]) == rec[k] for k in rec}
    Qo = json.load(open(art / "test_questions.json", encoding="utf-8")); orig_ids_ok = [tuple(q["head"]) for q in Qo] == heads(sp["test"])[: len(Qo)]
    cidx = {}
    for s_, r_, o_ in G:
        cidx.setdefault((s_, r_), set()).add(o_)
    vrels = value_relations(G)
    ext = extension(name, sp, cidx, a.extra, value_relations=vrels, batch_size=a.batch_size)
    n_value_in_pool = int(sum(r[1] in vrels for r in heads(pd.concat([sp["train"], sp["validation"]]))))
    val_orig = sum(q["relation"] in vrels for q in Qo)
    out = {"kg": name, "construction": {"pool": len(pool), "policy": sp["policy"], "seed": 42, "reproduces_recorded_split_same_order": reproduces, "reproduces_original_question_heads_same_order": bool(orig_ids_ok)},
           "value_relations": sorted(vrels), "original": {"questions": len(Qo), "answer_is_a_value": int(val_orig), "origin": "BRINK-original (v20 construction, reproduced)"},
           "extension": {"requested": a.extra, "available_after_excluding_value_relations": len(ext), "unused_pool_rows": int(len(sp["train"]) + len(sp["validation"])), "unused_pool_rows_with_value_answer_excluded": n_value_in_pool,
                         "batches": sorted({q["batch"] for q in ext}), "batch_size": a.batch_size, "origin": "BRINK-like (nsrag extension, NOT an official BRINK benchmark)", "question_text": "deterministic template (LLM text to be generated and validated at G-d)"}}
    # comparability with the original questions
    import numpy as np
    def dist(qs):
        c = _C(q["relation"] for q in qs); n = max(sum(c.values()), 1); return {k: v / n for k, v in c.items()}
    d0, d1 = dist(Qo), dist(ext); ks = set(d0) | set(d1)
    if ext:
        m = {k: 0.5 * (d0.get(k, 0) + d1.get(k, 0)) for k in ks}; kl = lambda p_, q_: sum(p_[k] * np.log(p_[k] / q_[k]) for k in p_ if p_.get(k, 0) > 0 and q_.get(k, 0) > 0)
        out["comparability"] = {"jensen_shannon_divergence_of_relation_distributions": round(0.5 * kl({k: d0.get(k, 0) for k in ks}, m) + 0.5 * kl({k: d1.get(k, 0) for k in ks}, m), 4),
                                "mean_pca_confidence_original": round(float(np.mean([q["pca_confidence"] for q in Qo])), 3), "mean_pca_confidence_extension": round(float(np.mean([q["pca_confidence"] for q in ext])), 3),
                                "top_relations_original": _C(q["relation"] for q in Qo).most_common(5), "top_relations_extension": _C(q["relation"] for q in ext).most_common(5)}
    # does the evidence generator find candidates for them?  (own incomplete graph per batch: only the batch's heads removed)
    if a.e8:
        rbr = rules_by_head_relation(load_rules(a.e8), 0.4)
        def availability(qs, removed_heads):
            inc = complete - removed_heads; idx = build_indexes(sorted(inc)); n_c = n_a = 0
            for q in qs:
                m_ = ns_retrieve_like(q["topic_entity"], inc, idx, GR, rbr, q["relation"], removed_heads, max_proofs=2000)
                n_c += bool(m_); n_a += any(q["hard_answer"] in (c["head"][0], c["head"][2]) for c in m_)
            return {"questions": len(qs), "with_a_candidate": n_c, "answer_entity_in_a_candidate": n_a}
        av = {"original (batch 0)": availability(Qo, {canonical_fact(q["head"]) for q in Qo})}
        for b in out["extension"]["batches"]:
            qs = [q for q in ext if q["batch"] == b]; av[f"extension batch {b}"] = availability(qs, {canonical_fact(q["head"]) for q in qs})
        out["evidence_availability"] = av
    Path(a.out).mkdir(parents=True, exist_ok=True)
    (Path(a.out) / "questions_original_reproduced.json").write_text(json.dumps(Qo, ensure_ascii=False, indent=1)); (Path(a.out) / "questions_brinklike_extension.json").write_text(json.dumps(ext, ensure_ascii=False, indent=1))
    out["files_sha256"] = {f: hashlib.sha256((Path(a.out) / f).read_bytes()).hexdigest() for f in ("questions_original_reproduced.json", "questions_brinklike_extension.json")}
    (Path(a.out) / "QUESTIONS_MANIFEST.json").write_text(json.dumps(out, indent=1, ensure_ascii=False)); print(json.dumps(out, indent=1, ensure_ascii=False))


def cmd_v24_build(a):
    """Builds the final prompts of the v24 campaign for one KG (CPU only, deterministic).  HARD GATE: no entity name may survive in a masked prompt."""
    import time
    from .v24 import build_kg, write_build
    t0 = time.time()
    res = build_kg(a.name, a.kg, a.e8, a.artifacts, n_ext=a.n_ext, n_rnd=a.n_rnd, cap_rnd=a.cap_rnd, seed=a.seed, n_donors=a.donors, checkpoints=a.checkpoints, log=lambda *x: print(f"[{time.time() - t0:7.1f}s]", *x, flush=True))
    write_build(res, a.out); r = res["report"]
    print(json.dumps({k: r[k] for k in ("sets", "pool", "unique_prompts", "prompt_index_rows", "residual_entity_names_in_masked_prompts", "by_set") + (("equivalence_with_recorded_v20_onehop_E2",) if "equivalence_with_recorded_v20_onehop_E2" in r else ())}, indent=1, ensure_ascii=False))
    if r["residual_entity_names_in_masked_prompts"]:
        raise SystemExit(f"GATE FAILED: {r['residual_entity_names_in_masked_prompts']} masked prompt(s) still contain an entity name: {r['residual_examples']}")


def cmd_v24_pilot(a):
    from .llm_local import pilot
    import traceback
    try:
        rep = pilot(a.build, a.kgs.split(), a.handle, backend=a.backend, n=a.n, batch_size=a.batch, out_path=str(Path(a.out) / "PILOT_REPORT.json") if a.out else None)
    except Exception as e:                                       # a crash must be READABLE without opening a log
        tb = traceback.format_exc()
        print("PILOT CRASHED:", repr(e), flush=True); print(tb, flush=True)
        if a.out:
            Path(a.out).mkdir(parents=True, exist_ok=True); (Path(a.out) / "PILOT_REPORT.json").write_text(json.dumps({"crashed": True, "error": repr(e), "traceback": tb.splitlines()[-12:]}, indent=1))
        raise SystemExit(3)
    print(json.dumps(rep, indent=1, ensure_ascii=False))


def cmd_v24_run(a):
    from .llm_local import run
    r = run(a.build, a.kgs.split(), a.responses, a.backend, a.handle, batch_size=a.batch, max_seconds=a.max_seconds, limit=a.limit, log=lambda *x: print(*x, flush=True))
    print(json.dumps(r, indent=1))


def cmd_v24_analyze(a):
    from .v24_analysis import analyze
    R = analyze(a.build, a.kgs.split(), a.responses, a.out)
    pd.set_option("display.width", 220); print(R[R.primary][["kg", "contrast", "n", "differential_exposure", "mean", "ci_lo", "ci_hi", "p", "p_holm", "testable", "supported"]].round(4).to_string(index=False))


def _ec_kw(a):
    from .ec import KINDS, KINDS_EC2, LEVELS, LEVELS_EC2
    return {"levels": LEVELS_EC2, "kinds": KINDS_EC2, "true_candidate": True} if getattr(a, "variant", "ec1") == "ec2" else {"levels": LEVELS, "kinds": KINDS, "true_candidate": False}


def cmd_ec_build(a):
    """E-C: the prompts of the injection experiment (CPU, deterministic).  HARD GATES: no entity name in a masked prompt; the shape must act on the graph; enough distractors."""
    import time
    from .ec import build_ec, gates, write_ec
    t0 = time.time()
    res = build_ec(a.name, a.kg, a.shapes, a.e8, n_q=a.n_q, seed=a.seed, cap=a.cap, **_ec_kw(a), log=lambda *x: print(f"[{time.time() - t0:7.1f}s]", *x, flush=True))
    write_ec(res, a.out); print(json.dumps(res["report"], indent=1, ensure_ascii=False))
    bad = gates(res["report"])
    if bad:
        raise SystemExit("GATE FAILED: " + "; ".join(bad))


def cmd_ec_analyze(a):
    from .ec_analysis import analyze_ec
    R, rep = analyze_ec(a.build, a.name, a.responses, a.out, **_ec_kw(a))
    pd.set_option("display.width", 220); print(R[R.primary][["contrast", "level", "n", "changed", "mean", "ci_lo", "ci_hi", "p", "p_holm", "testable", "supported"]].round(4).to_string(index=False)); print("rho* :", rep["rho_star"])


def cmd_natural_audit(a):
    """Audit WITHOUT any LLM: what the differential SHACL check would do to the candidates the v24 campaign really shows (read-only; same builder, same removed facts)."""
    import time
    from .natural_audit import natural_audit, write_audit
    t0 = time.time()
    S, df = natural_audit(a.name, a.kg, a.e8, a.artifacts, a.shapes, only=tuple(a.sets.split()), n_ext=a.n_ext, seed=a.seed, shape=(a.shape_names.split() if a.shape_names else None), n_rnd=a.n_rnd, cap_rnd=a.cap_rnd, log=lambda *x: print(f"[{time.time() - t0:7.1f}s]", *x, flush=True))
    write_audit(S, df, a.out, a.name); print(json.dumps(S, indent=1, ensure_ascii=False))


def cmd_m3(a):
    """M3 helpers (CPU only; AMIE itself is run by examples/run_m3.sh)."""
    from . import m3
    if a.step == "prepare":
        print(json.dumps(m3.prepare(a.kg, a.questions_json, a.out, a.name), indent=1))
    elif a.step == "convert":
        print(json.dumps(m3.convert_amie(a.raw, a.out_csv)))
    elif a.step == "compare":
        r = m3.compare(a.csv_a, a.csv_b, label_a=a.label_a, label_b=a.label_b); Path(a.out_json).write_text(json.dumps(r, indent=1)); print(json.dumps(r, indent=1))
    elif a.step == "replay":
        r = m3.replay(a.kg, a.questions_json, dict(x.split("=", 1) for x in a.rules), cap=a.cap); Path(a.out_json).write_text(json.dumps(r, indent=1)); print(json.dumps(r, indent=1))


def cmd_provenance(a):
    from .manifest import kg_fact_sheet
    print(json.dumps(kg_fact_sheet(a.kg, a.name), indent=2))


def cmd_make_gi(a):
    """Write G_I (the complete graph without the heads of the queries) as N-Triples, plus the list of removed heads.
    Re-run the CoPCA validation and constraint-driven PCA calculator on this file to obtain statistics that never saw the test facts."""
    from .kg import write_incomplete_nt
    gc, rules, Q = _load(a)
    out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    info = write_incomplete_nt(a.kg_nt or a.kg, {q.head for q in Q}, str(out / "G_I.nt"))
    with open(out / "removed_heads.tsv", "w", encoding="utf-8") as f:
        for q in Q:
            f.write("\t".join(q.head) + "\n")
    print(json.dumps({**info, "queries": len(Q), "G_I": str(out / "G_I.nt")}))


def cmd_audit(a):
    from .constraints import make_negatives
    from .kg import Graph
    gc, rules, Q = _load(a)
    au = _shapes(a, gc, Q)
    gi = gc.without({q.head for q in Q})
    true = [q.head for q in Q]
    neg = make_negatives(gc, true, a.negatives_per_fact, a.seed, corrupt=a.corrupt)
    T = au.audit(true, neg)
    Path(a.out).mkdir(parents=True, exist_ok=True); T.to_csv(Path(a.out) / "SHAPE_AUDIT.csv", index=False)
    pd.set_option("display.width", 220); print(T.round(4).to_string(index=False))


def cmd_rag(a):
    from .context import EvidenceStore
    from .kg import IdMask
    from .llm import MockLLM, OpenAICompat
    from .rag import CONDITIONS, Runner, summarize
    from .symbolic import standard_policies
    gc, rules, Q = _load(a)
    gi = gc.without({q.head for q in Q})
    au = _shapes(a, gc, Q) if a.shapes else None
    invalid = au.violating_entities() if au else frozenset()
    llm = MockLLM() if a.mock else OpenAICompat(a.llm_url, a.llm_model, str(Path(a.out) / "llm_cache"))
    run = Runner(gi, rules, standard_policies(rules, a.tau, a.smooth_k), llm, EvidenceStore(str(Path(a.out) / "evidence.jsonl")), a.dataset,
                 mask=IdMask(a.seed, a.mask_ids), invalid=invalid, auditor=au)
    for c in a.conditions:
        recs = run.run(c, Q, str(Path(a.out) / f"{c}.jsonl"))
        print(c, json.dumps({k: round(v, 3) if isinstance(v, float) else v for k, v in summarize(recs).items()}))


def cmd_export(a):
    from .digimon import export_dataset
    from .kg import IdMask
    gc, rules, Q = _load(a)
    print(export_dataset(a.out, gc.without({q.head for q in Q}), Q, IdMask(a.seed, a.mask_ids)))


def cmd_manifest(a):
    from .manifest import build_manifest
    inputs = dict(kg=a.kg, e8=a.e8, questions=a.questions, shapes=a.shapes)
    m = build_manifest(inputs, {"seed": a.seed, "tau": a.tau, "random_heldout": a.random_heldout}, str(Path(a.out) / "MANIFEST.json"))
    print(json.dumps(m, indent=2)[:1500])


def main(argv=None):
    ap = argparse.ArgumentParser(prog="nsrag")
    sub = ap.add_subparsers(dest="cmd", required=True)
    def common(p, shapes=True):
        p.add_argument("--kg", required=True, help="complete graph, N-Triples (.nt) or 3-column TSV")
        p.add_argument("--kg-nt", default=None, help="N-Triples with full URIs for SHACL (defaults to --kg)")
        p.add_argument("--e8", required=True, help="CoPCA E8 file (rules with PCA, PCA_valid, PCA_invalid)")
        p.add_argument("--questions", default=None); p.add_argument("--random-heldout", type=int, default=0)
        p.add_argument("--seed", type=int, default=42); p.add_argument("--tau", type=float, default=0.4); p.add_argument("--smooth-k", type=float, default=5.0)
        p.add_argument("--only-relations", default=None); p.add_argument("--exclude-relations", default=None)
        p.add_argument("--shapes", default=None, help="SHACL shapes (Turtle): enables entity validity on G_I and constraint statuses")
        p.add_argument("--out", default="./nsrag_out")
    p = sub.add_parser("symbolic"); common(p); p.add_argument("--lambda-grid", action="store_true"); p.add_argument("--kge", action="store_true")
    p.add_argument("--kge-epochs", type=int, default=150); p.set_defaults(f=cmd_symbolic)
    p = sub.add_parser("leakage"); common(p); p.add_argument("--merge-local-names", action="store_true", help="old behaviour: merge IRIs of different namespaces that share a local name (the original calculator keeps them apart)")
    p.add_argument("--free-this", action="store_true", help="read `?this` inside FILTER as a FREE variable, as Trav-SHACL did for DB100K LocationTimeZoneShape: reproduces the CoPCA partition exactly"); p.add_argument("--boot", type=int, default=5000); p.add_argument("--copca-violated", default=None, help="CoPCA targets_violated.log of the complete graph (regimes X1 and X4)"); p.set_defaults(f=cmd_leakage)
    p = sub.add_parser("compare-partitions"); p.add_argument("--kg", required=True); p.add_argument("--shapes", required=True); p.add_argument("--copca-violated", required=True)
    p.add_argument("--out", default="./nsrag_out")
    p.add_argument("--free-this", action="store_true", help="treat `?this` inside a FILTER as a FREE variable (not the focus node): tests whether Trav-SHACL read DB100K LocationTimeZoneShape that way")
    p.set_defaults(f=cmd_compare_partitions)
    p = sub.add_parser("estimator-decomposition"); common(p); p.add_argument("--boot", type=int, default=3000); p.add_argument("--merge-local-names", action="store_true"); p.set_defaults(f=cmd_estimator_decomposition)
    p = sub.add_parser("latency"); common(p); p.add_argument("--merge-local-names", action="store_true"); p.add_argument("--free-this", action="store_true"); p.set_defaults(f=cmd_latency)
    p = sub.add_parser("make-questions"); p.add_argument("--artifacts", required=True); p.add_argument("--kg", required=True); p.add_argument("--e8", default=None); p.add_argument("--name", required=True)
    p.add_argument("--extra", type=int, default=1000); p.add_argument("--batch-size", type=int, default=100); p.add_argument("--out", default="./nsrag_out"); p.set_defaults(f=cmd_make_questions)
    p = sub.add_parser("controls-audit"); p.add_argument("--artifacts", required=True); p.add_argument("--checkpoints", required=True); p.add_argument("--name", required=True); p.add_argument("--kg", default=None)
    p.add_argument("--salt", default="nsrag-v24"); p.add_argument("--seed", type=int, default=42); p.add_argument("--e8", default=None); p.add_argument("--donors-from-groundings", type=int, default=0)
    p.add_argument("--out", default="./nsrag_out"); p.set_defaults(f=cmd_controls_audit)
    p = sub.add_parser("v24-build"); p.add_argument("--name", required=True); p.add_argument("--kg", required=True); p.add_argument("--e8", required=True); p.add_argument("--artifacts", required=True); p.add_argument("--checkpoints", default=None)
    p.add_argument("--n-ext", type=int, default=1000); p.add_argument("--n-rnd", type=int, default=1000); p.add_argument("--cap-rnd", type=int, default=300); p.add_argument("--donors", type=int, default=1500); p.add_argument("--seed", type=int, default=42)
    p.add_argument("--out", required=True); p.set_defaults(f=cmd_v24_build)
    p = sub.add_parser("natural-audit"); p.add_argument("--name", required=True); p.add_argument("--kg", required=True); p.add_argument("--e8", required=True); p.add_argument("--artifacts", required=True); p.add_argument("--shapes", required=True)
    p.add_argument("--sets", default="EXT"); p.add_argument("--shape-names", default=None); p.add_argument("--n-rnd", type=int, default=1000); p.add_argument("--cap-rnd", type=int, default=300); p.add_argument("--n-ext", type=int, default=1000); p.add_argument("--seed", type=int, default=42); p.add_argument("--out", required=True); p.set_defaults(f=cmd_natural_audit)
    p = sub.add_parser("m3"); p.add_argument("step", choices=["prepare", "convert", "compare", "replay"]); p.add_argument("--name", default=""); p.add_argument("--kg", default=""); p.add_argument("--questions-json", default="")
    p.add_argument("--out", default=""); p.add_argument("--raw", default=""); p.add_argument("--out-csv", default=""); p.add_argument("--csv-a", default=""); p.add_argument("--csv-b", default=""); p.add_argument("--label-a", default="A"); p.add_argument("--label-b", default="B")
    p.add_argument("--out-json", default=""); p.add_argument("--rules", nargs="*", default=[]); p.add_argument("--cap", type=int, default=100); p.set_defaults(f=cmd_m3)
    p = sub.add_parser("v24-pilot"); p.add_argument("--build", required=True); p.add_argument("--kgs", required=True); p.add_argument("--handle", default=None); p.add_argument("--backend", default="hf"); p.add_argument("--n", type=int, default=50)
    p.add_argument("--batch", type=int, default=8); p.add_argument("--out", default=None); p.set_defaults(f=cmd_v24_pilot)
    p = sub.add_parser("v24-run"); p.add_argument("--build", required=True); p.add_argument("--kgs", required=True); p.add_argument("--responses", required=True); p.add_argument("--handle", default=None); p.add_argument("--backend", default="hf")
    p.add_argument("--batch", type=int, default=8); p.add_argument("--max-seconds", type=float, default=None); p.add_argument("--limit", type=int, default=None); p.set_defaults(f=cmd_v24_run)
    p = sub.add_parser("v24-analyze"); p.add_argument("--build", required=True); p.add_argument("--kgs", required=True); p.add_argument("--responses", required=True); p.add_argument("--out", required=True); p.set_defaults(f=cmd_v24_analyze)
    p = sub.add_parser("ec-build"); p.add_argument("--name", required=True); p.add_argument("--kg", required=True); p.add_argument("--shapes", required=True); p.add_argument("--e8", default=None)
    p.add_argument("--n-q", type=int, default=400); p.add_argument("--cap", type=int, default=100); p.add_argument("--seed", type=int, default=42); p.add_argument("--out", required=True); p.add_argument("--variant", choices=["ec1", "ec2"], default="ec1"); p.set_defaults(f=cmd_ec_build)
    p = sub.add_parser("ec-analyze"); p.add_argument("--build", required=True); p.add_argument("--name", required=True); p.add_argument("--responses", required=True); p.add_argument("--out", required=True); p.add_argument("--variant", choices=["ec1", "ec2"], default="ec1"); p.set_defaults(f=cmd_ec_analyze)
    p = sub.add_parser("evidence-equivalence"); p.add_argument("--kg", required=True); p.add_argument("--e8", required=True); p.add_argument("--artifacts", required=True, help="v20 artifacts/<KG> (test_questions.json, groundings_E2.json, rules_copca_original_audit.csv)")
    p.add_argument("--checkpoints", required=True, help="v20 checkpoints root: <root>/<model>/<KG>/<retriever>/E2_*.jsonl"); p.add_argument("--name", required=True); p.add_argument("--tau", type=float, default=0.4)
    p.add_argument("--caps", type=int, nargs="+", default=[20, 2000]); p.add_argument("--orderings", type=int, default=15); p.add_argument("--explain", type=int, default=0, help="K random orderings to explain each difference with v20")
    p.add_argument("--out", default="./nsrag_out"); p.set_defaults(f=cmd_evidence_equivalence)
    p = sub.add_parser("fusion-probe"); common(p); p.add_argument("--merge-local-names", action="store_true"); p.add_argument("--free-this", action="store_true"); p.set_defaults(f=cmd_fusion_probe)
    p = sub.add_parser("delta-rerank"); common(p); p.add_argument("--subset", action="append", default=[], help="LABEL:Shape1,Shape2 (repeatable)"); p.add_argument("--merge-local-names", action="store_true")
    p.add_argument("--free-this", action="store_true"); p.set_defaults(f=cmd_delta_rerank)
    p = sub.add_parser("shape-subsets"); common(p); p.add_argument("--subset", action="append", default=[], help='LABEL:Shape1,Shape2  (repeatable), e.g. "MB:MusicianBandShape"')
    p.add_argument("--boot", type=int, default=3000); p.add_argument("--merge-local-names", action="store_true"); p.add_argument("--free-this", action="store_true"); p.set_defaults(f=cmd_shape_subsets)
    p = sub.add_parser("verify-copca"); p.add_argument("--kg", required=True); p.add_argument("--e8", required=True); p.add_argument("--copca-violated", required=True)
    p.add_argument("--max-rules", type=int, default=0); p.add_argument("--tau", type=float, default=0.4); p.add_argument("--dump", default=None, help="CSV, one row per rule")
    p.add_argument("--strict", action="store_true", help="exit with an error if a log entity is absent from the graph or a computable rule is not reproduced")
    p.add_argument("--merge-local-names", action="store_true", help="old behaviour: merge relations of different namespaces that share a local name"); p.set_defaults(f=cmd_verify_copca)
    p = sub.add_parser("provenance"); p.add_argument("--kg", required=True); p.add_argument("--name", default=None, help="FrenchRoyalty | DB100K | YAGO3-10"); p.set_defaults(f=cmd_provenance)
    p = sub.add_parser("make-gi"); common(p); p.set_defaults(f=cmd_make_gi)
    p = sub.add_parser("audit-shapes"); common(p); p.add_argument("--negatives-per-fact", type=int, default=3)
    p.add_argument("--corrupt", choices=["object", "subject", "both"], default="object", help="how negatives are built; report the verdict under object AND subject corruption")
    p.add_argument("--free-this", action="store_true", help="read `?this` inside FILTER as a free variable (Trav-SHACL reading of DB100K LocationTimeZoneShape)"); p.set_defaults(f=cmd_audit)
    p = sub.add_parser("rag"); common(p); p.add_argument("--dataset", default="KG"); p.add_argument("--conditions", nargs="+", default=["G1", "N1", "N2"])
    p.add_argument("--mock", action="store_true"); p.add_argument("--llm-url", default="http://127.0.0.1:8000/v1"); p.add_argument("--llm-model", default="llama-3.1-8b-instruct")
    p.add_argument("--mask-ids", action="store_true"); p.set_defaults(f=cmd_rag)
    p = sub.add_parser("export-digimon"); common(p); p.add_argument("--mask-ids", action="store_true"); p.set_defaults(f=cmd_export)
    p = sub.add_parser("manifest"); common(p); p.set_defaults(f=cmd_manifest)
    a = ap.parse_args(argv)
    if a.cmd not in ("manifest", "provenance", "verify-copca", "compare-partitions", "evidence-equivalence", "controls-audit", "make-questions", "v24-build", "v24-pilot", "v24-run", "v24-analyze", "ec-build", "ec-analyze", "natural-audit", "m3") and not (a.questions or a.random_heldout):
        ap.error("give --questions or --random-heldout")
    a.f(a)


if __name__ == "__main__":
    main()
