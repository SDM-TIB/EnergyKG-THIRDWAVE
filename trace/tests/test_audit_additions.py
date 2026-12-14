"""Tests of the additions made after the cross-audit: strict E8 loading, functional-variable awareness, statistics recomputed on a graph,
paired inference (Holm), BRINK normalisation modes, directed DIGIMON export, provenance, G_I as a file."""
import json

import networkx as nx
import numpy as np
import pandas as pd
import pytest

from nsrag.kg import Graph, IdMask, incomplete_graph, load_queries, read_triples, to_graphml, write_incomplete_nt
from nsrag.manifest import kg_fact_sheet
from nsrag.metrics import aggregate, process_prediction
from nsrag.rules import Rule, conditional_stats, fun_side_table, load_rules, resolve_columns
from nsrag.stats import contrast_table, holm, paired_bootstrap, sign_flip_p
from nsrag.symbolic import Policy, candidate_scores


# ------------------------------------------------------------------------------------------------ strict E8 loading
YAGO_LIKE = ("Body,Head,Head Coverage,Standard_Confidence,Pca_Confidence,Support,Body_Size,Pca_Body_Size,Functional_variable,PCA_valid,PCA_invalid\n"
             "?a  r  ?b,?a  s  ?b,0.5,0.4,0.6,3,5,4,?a,0.7,0.2\n"
             "Mining done in 1 min 46.580 s,,,,,,,,,0.0,0.0\n"
             "Total time 1 min 53.870 s,,,,,,,,,0.0,0.0\n")


def test_yago_schema_is_read_and_amie_footer_lines_are_not_rules(tmp_path):
    p = tmp_path / "e8.csv"; p.write_text(YAGO_LIKE)
    info = {}
    R = load_rules(str(p), info=info)
    assert len(R) == 1 and info["footer_rows_dropped"] == 2 and info["footer_examples"][0].startswith("Mining done")
    assert R[0].pca == 0.6 and R[0].pv == 0.7 and R[0].pi == 0.2 and R[0].support == 3 and R[0].pca_body == 4      # not silently 0


def test_missing_required_column_is_an_error_not_a_zero(tmp_path):
    p = tmp_path / "e8.csv"; p.write_text("Body,Head,Functional_variable,PCA_valid,PCA_invalid\n?a r ?b,?a s ?b,?a,0.1,0.2\n")
    with pytest.raises(ValueError, match="lacks required columns"):
        load_rules(str(p))
    with pytest.raises(ValueError):
        resolve_columns(["Body"])


def test_nan_is_refused_unless_a_policy_says_otherwise(tmp_path):
    p = tmp_path / "e8.csv"
    p.write_text("Body,Head,Functional_variable,PCA_Confidence,PCA_valid,PCA_invalid\n?a r ?b,?a s ?b,?a,0.5,,0.2\n")
    with pytest.raises(ValueError, match="refusing to substitute 0"):
        load_rules(str(p))
    R = load_rules(str(p), nan_policy="pca")
    assert R[0].pv == 0.5 and R[0].pi == 0.2                                  # neutral prior = the rule's PCA, never 0


def test_fun_side_of_each_rule(family):
    R = load_rules(family["e8"])
    assert [r.fun_side for r in R] == ["subject", "subject", "subject"] and fun_side_table(R) == {"subject": 3}
    assert Rule(0, (), ("?a", "r", "?b"), "?b", 0, 0, 0).fun_side == "object" and Rule(0, (), ("?a", "r", "?b"), "?c", 0, 0, 0).fun_side == "other"


# ------------------------------------------------------------------------------------------------ statistics recomputed on a graph
def _cond_graph():
    return Graph({("p1", "parent", "c1"), ("p1", "parent", "c2"), ("p1", "parent", "c3"), ("c1", "child", "p1"), ("c2", "child", "p1"), ("c3", "child", "p9")})


def test_conditional_stats_by_hand():
    rule = Rule(0, (("?x", "parent", "?y"),), ("?y", "child", "?x"), "?y", 0.0, 0.0, 0.0)
    # PCA body: (p1,c1) (p1,c2) (p1,c3); support: c1, c2 (c3 has a child fact about another parent).  invalid functional entities: c1, c3
    r = conditional_stats(_cond_graph(), [rule], {"c1", "c3"}, k=0.0)[0]
    assert (r.pca, r.pv, r.pi) == (pytest.approx(2 / 3), 1.0, 0.5) and (r.sv, r.bv, r.si, r.bi) == (1, 1, 1, 2)
    s = conditional_stats(_cond_graph(), [rule], {"c1", "c3"}, k=3.0)[0]                   # shrinkage toward the PCA with 3 pseudo-counts
    assert (s.pv, s.pi) == (pytest.approx((1 + 3 * 2 / 3) / 4), pytest.approx((1 + 3 * 2 / 3) / 5))


def test_statistics_on_the_incomplete_graph_do_not_see_the_removed_fact():
    G = _cond_graph(); rule = Rule(0, (("?x", "parent", "?y"),), ("?y", "child", "?x"), "?y", 0, 0, 0)
    full = conditional_stats(G, [rule], set())[0]; inc = conditional_stats(G.without({("c2", "child", "p1")}), [rule], set())[0]
    assert full.support == 2 and inc.support == 1 and inc.pca < full.pca


# ------------------------------------------------------------------------------------------------ functional-variable awareness
def test_functional_variable_awareness_changes_which_entity_decides():
    pol = Policy("c", np.ones(1, bool), (np.array([0.8]), np.array([0.2])), funvar_aware=True)
    # one rule whose functional variable is the OBJECT variable: the candidate's validity decides, not the topic's
    derived = {0: {"x"}}
    aware = candidate_scores(derived, pol, entity_invalid=False, invalid={"x"}, fun_sides=["object"])
    blind = candidate_scores(derived, Policy("c", np.ones(1, bool), (np.array([0.8]), np.array([0.2]))), False, invalid={"x"}, fun_sides=["object"])
    subj = candidate_scores(derived, pol, entity_invalid=False, invalid={"x"}, fun_sides=["subject"])
    assert aware["x"] == 0.2 and blind["x"] == 0.8 and subj["x"] == 0.8


# ------------------------------------------------------------------------------------------------ paired inference
def test_holm_matches_a_hand_computation():
    assert holm({"a": 0.01, "b": 0.04, "c": 0.03}) == {"a": pytest.approx(0.03), "c": pytest.approx(0.06), "b": pytest.approx(0.06)}
    assert holm({"a": 0.5, "b": 0.001})["a"] == 0.5


def test_sign_flip_exact_and_degenerate_cases():
    assert sign_flip_p([1, 1, 1, 1]) == pytest.approx(2 / 16) and sign_flip_p([0, 0, 0]) == 1.0
    assert sign_flip_p(np.ones(40)) < 1e-3 and sign_flip_p(np.r_[np.ones(20), -np.ones(20)]) > 0.9


def test_contrast_table_reports_zero_discordance_instead_of_claiming_equivalence():
    s = {"A": np.zeros(100), "B": np.zeros(100), "C": np.r_[np.ones(30), np.zeros(70)]}
    T = contrast_table(s, [("A-B", "A", "B"), ("C-B", "C", "B")], boot=500).set_index("contrast")
    assert T.loc["A-B", "discordant_questions"] == 0 and T.loc["A-B", "zero_discordance_upper_bound"] == pytest.approx(0.03) and T.loc["A-B", "p_raw"] == 1.0
    assert T.loc["C-B", "mean_diff"] == pytest.approx(0.3) and T.loc["C-B", "p_holm"] <= 2 * T.loc["C-B", "p_raw"] + 1e-12
    m, lo, hi = paired_bootstrap(np.r_[np.ones(30), np.zeros(70)], 500); assert lo <= m <= hi


# ------------------------------------------------------------------------------------------------ BRINK modes
def test_brink_normalisation_modes_are_explicit():
    assert process_prediction("ent_1 ent_2") == {"ent1 ent2"}                                   # default: commas / newlines only
    assert process_prediction("ent_1 ent_2", split_on_spaces=True) == {"ent1", "ent2"}
    assert process_prediction("<pad> ent_1", strip_pad=True) == {"ent1"} and "pad" in " ".join(process_prediction("<pad> ent_1"))
    rows = [("xx yy", ["xx"], "xx")]
    assert aggregate(rows)["hits_any"] == 0.0 and aggregate(rows, split_on_spaces=True)["hits_any"] == 1.0


# ------------------------------------------------------------------------------------------------ DIGIMON export
def test_directed_export_keeps_the_direction_of_relations(tmp_path):
    G = Graph({("a", "father", "b"), ("b", "child", "a")})
    to_graphml(G, str(tmp_path / "d.graphml")); to_graphml(G, str(tmp_path / "u.graphml"), directed=False)
    D, U = nx.read_graphml(tmp_path / "d.graphml"), nx.read_graphml(tmp_path / "u.graphml")
    assert D.is_directed() and D.number_of_edges() == 2 and D["a"]["b"]["relation_name"] == "father" and D["b"]["a"]["relation_name"] == "child"
    assert not U.is_directed() and U.number_of_edges() == 1 and set(U["a"]["b"]["relation_name"].split("|")) == {"father", "child"}


# ------------------------------------------------------------------------------------------------ provenance and G_I
def test_fact_sheet_reports_counts_and_hash(family):
    s = kg_fact_sheet(family["kg"], "FrenchRoyalty")
    assert len(s["sha256"]) == 64 and s["canonical_triples"] == len(set(family["triples"])) and s["relations"] == 4 and "official_copca_readme" in s
    assert s["difference_triples_vs_readme"]["canonical_triples"] == s["canonical_triples"] - 10526


def test_write_incomplete_nt_is_g_i_as_a_file(family, tmp_path):
    G = Graph(read_triples(family["kg"])); Q = load_queries(family["questions"], G)
    info = write_incomplete_nt(family["kg"], {q.head for q in Q}, str(tmp_path / "gi.nt"))
    GI = Graph(read_triples(str(tmp_path / "gi.nt")))
    assert info["dropped"] == len(Q) and GI.facts == incomplete_graph(G, Q).facts


# ------------------------------------------------------------------------------------------------ re-implementation of the CoPCA calculator
def _calc_graph():
    return Graph({("p1", "parent", "c1"), ("p1", "parent", "c2"), ("p2", "parent", "c3"),
                  ("c1", "child", "p1"), ("c2", "child", "p1"), ("c3", "child", "p9")})


def _calc_rule():
    return Rule(0, (("?a", "parent", "?b"),), ("?b", "child", "?a"), "?b", 0, 0, 0)


def test_copca_stats_by_hand_distinct_anchor_entities():
    """Anchor ?a, DISTINCT entities: body anchors {p1, p2}; head holds for p1 only (c3's child fact concerns another parent); PCA body = both."""
    from nsrag.rules import copca_stats
    r = copca_stats(_calc_graph(), [_calc_rule()], {"p2"})[0]
    assert (r.sv, r.si, r.bv, r.bi) == (1, 0, 1, 1) and (r.pv, r.pi) == (1.0, 0.0)
    s = copca_stats(_calc_graph(), [_calc_rule()], {"p1"})[0]
    assert (s.sv, s.si, s.bv, s.bi) == (0, 1, 1, 1) and (s.pv, s.pi) == (0.0, 1.0)
    z = copca_stats(_calc_graph(), [_calc_rule()], set())[0]                               # nobody invalid: PCA_invalid is 0 (empty denominator), as in the original
    assert (z.bi, z.pi) == (0, 0.0) and z.pv == 0.5


def test_anchor_variable_is_a_not_the_functional_variable():
    from nsrag.rules import anchor_variable
    assert anchor_variable(_calc_rule()) == "?a" and _calc_rule().fun_var == "?b"
    assert anchor_variable(Rule(0, (("?x", "r", "?y"),), ("?y", "s", "?x"), "?x", 0, 0, 0)) == "?x"          # no ?a: first variable in sorted order


def test_derive_anchored_and_anchor_conditional_policy():
    from nsrag.rules import derive_anchored, index_by_head
    G = _calc_graph().without({("c1", "child", "p1")})
    R = [_calc_rule()]
    d = derive_anchored(G, R, index_by_head(R), "c1", "child")
    assert d == {0: {"p1": {"p1"}}}                                                         # candidate p1, anchored by the entity bound to ?a (= p1, the candidate)
    pol = Policy("a", np.ones(1, bool), (np.array([0.9]), np.array([0.1])), anchor_aware=True)
    topic_based = Policy("t", np.ones(1, bool), (np.array([0.9]), np.array([0.1])))
    assert candidate_scores({0: {"p1"}}, pol, False, invalid={"p1"}, anchored=d)["p1"] == 0.1          # the candidate is invalid -> PCA_invalid
    assert candidate_scores({0: {"p1"}}, topic_based, False, invalid={"p1"})["p1"] == 0.9               # the topic (c1) is valid -> PCA_valid: not the same rule


def test_copca_stats_cache_gives_identical_results_and_reuses_the_joins():
    from nsrag.rules import copca_stats
    G, R = _calc_graph(), [_calc_rule()]
    cache = {}
    a1 = copca_stats(G, R, {"p2"}, cache=cache); a2 = copca_stats(G, R, {"p1"}, cache=cache)       # two partitions of the SAME graph
    assert a1 == copca_stats(G, R, {"p2"}) and a2 == copca_stats(G, R, {"p1"}) and set(cache) == {0}
    assert (a1[0].sv, a1[0].si) != (a2[0].sv, a2[0].si)                                               # the partition does change the counts


# ------------------------------------------------------------------------------------------------ name collisions, verification diagnostics, evaluation counters
def _collision_nt(tmp_path):
    ns, other = "http://a.org/", "http://b.org/"
    rdf = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    lines = [f"<{ns}x1> <{ns}type> <{ns}C> .", f"<{ns}x2> <{ns}type> <{ns}C> .", f"<{ns}x1> <{rdf}> <{ns}Person> .", f"<{ns}x2> <{rdf}> <{ns}Person> .",
             f"<{ns}x1> <{ns}r> <{ns}Paris> .", f"<{ns}x2> <{ns}r> <{other}Paris> .", f"<{ns}x3> <{ns}r> <{ns}Paris> ."]
    p = tmp_path / "c.nt"; p.write_text("\n".join(lines) + "\n"); return str(p)


def test_canon_keeps_colliding_relations_and_entities_apart(tmp_path):
    from nsrag.kg import Canon, iri_collisions, read_triples
    p = _collision_nt(tmp_path)
    merged = read_triples(p)                                                          # default: local names, merging
    kept = read_triples(p, disambiguate=True)
    assert merged != kept and (("x2", "r", "Paris") in merged) and (("x2", "r", "b_org:Paris") in kept)      # merged: one `Paris`, one `type`; kept: apart
    c = Canon.from_nt(p)
    assert c.rel("<http://a.org/type>") == "type" and c.rel("<http://www.w3.org/1999/02/22-rdf-syntax-ns#type>").endswith(":type")
    assert c.ent("http://a.org/Paris") == "Paris" and c.ent("http://b.org/Paris") != "Paris"                        # majority namespace keeps the local name
    info = iri_collisions(p)
    assert info["colliding_relation_local_names"] == 1 and info["colliding_entity_local_names"] == 1


def test_validation_log_is_read_through_the_same_canonicalisation(tmp_path):
    from nsrag.cli import _read_copca_log
    from nsrag.kg import Canon
    p = _collision_nt(tmp_path); c = Canon.from_nt(p)
    log = tmp_path / "v.log"; log.write_text("!<http://s/S>(http://a.org/Paris),\n!<http://s/S>(http://b.org/Paris),\n")
    assert _read_copca_log(str(log)) == {"Paris"}                                      # merged: one entity
    assert len(_read_copca_log(str(log), c)) == 2                                      # kept apart: two entities


def test_budget_exhausted_rules_are_reported_not_counted_as_reproduced():
    from nsrag.rules import copca_stats
    rep = {}
    out = copca_stats(_calc_graph(), [_calc_rule()], set(), max_bindings=1, report=rep)
    assert rep["exhausted"] == [0] and out[0].pv == 0.0                              # file statistics returned unchanged, flagged


def test_evaluate_counters_tell_a_null_effect_from_an_impossible_one(family):
    from nsrag.symbolic import evaluate
    G = Graph(read_triples(family["kg"])); R = load_rules(family["e8"]); Q = load_queries(family["questions"], G)
    from nsrag.symbolic import Deriver, standard_policies
    pol = standard_policies(R); ref = next(n for n in pol if n.startswith("P1 "))
    T, ranks = evaluate(Q, Deriver(G.without({q.head for q in Q}), R), pol, reference=ref, boot=50, return_ranks=True)
    assert {"queries_multi_candidate", "queries_rank_changed_vs_ref", "queries_top1_changed_vs_ref"} <= set(T.columns)
    r = T.set_index("policy").loc[ref]
    assert r["queries_rank_changed_vs_ref"] == 0 and r["queries_top1_changed_vs_ref"] == 0 and len(ranks[ref]) == len(Q)


def test_hub_join_rule_is_computed_by_seeding_on_the_head_subjects():
    """DB100K rule 3062 (`?a type ?f  ?b type ?f => ?a similar ?b`): the full body join (40,000 pairs here) exceeds the budget, the seeded enumeration does not."""
    from nsrag.rules import copca_stats
    ent = [f"e{i}" for i in range(200)]
    G = Graph({(e, "type", "C") for e in ent} | {("e0", "similar", "e1"), ("e0", "similar", "e2"), ("e1", "similar", "e0")})
    rule = Rule(0, (("?a", "type", "?f"), ("?b", "type", "?f")), ("?a", "similar", "?b"), "?a", 0, 0, 0)
    rep = {}
    r = copca_stats(G, [rule], {"e1"}, max_bindings=5000, report=rep)[0]
    assert rep["exhausted"] == [] and (r.sv, r.si, r.bv, r.bi) == (1, 1, 1, 1) and r.pca == pytest.approx(3 / 400)


def test_shape_auditor_uses_the_same_canonical_names_as_the_graph(tmp_path):
    """With a Canon the focus nodes are reported under the graph's canonical names (a minority-namespace IRI keeps its disambiguated name)."""
    import rdflib
    from nsrag.constraints import ShapeAuditor
    from nsrag.kg import Canon
    ns, other = "http://a.org/", "http://b.org/"
    nt = tmp_path / "c.nt"
    nt.write_text("".join(f"<{s}> <{ns}p> <{o}> .\n" for s, o in [(ns + "x1", ns + "Paris"), (other + "x2", ns + "Paris"), (ns + "x2", ns + "Paris")]) +
                  f"<{ns}x1> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <{ns}T> .\n<{other}x2> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <{ns}T> .\n")
    ttl = (f"@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix ex: <{ns}> .\n<{ns}S> a sh:NodeShape ; sh:targetClass ex:T ;\n"
           f"  sh:sparql [ sh:select \"SELECT $this WHERE {{ $this <{ns}p> ?o }}\" ] .\n")
    (tmp_path / "s.ttl").write_text(ttl)
    data = rdflib.Graph(); data.parse(str(nt), format="nt"); sh = rdflib.Graph(); sh.parse(str(tmp_path / "s.ttl"), format="turtle")
    plain = ShapeAuditor(data, sh).violating_entities()
    canon = Canon.from_nt(str(nt)); kept = ShapeAuditor(data, sh, canon=canon).violating_entities()
    assert plain == {"x1", "x2"} and kept == {canon.ent(ns + "x1"), canon.ent(other + "x2")} and len(kept) == 2 and canon.ent(other + "x2") != "x2"


# ------------------------------------------------------------------------------------------------ partition comparison per shape, exposure descriptors
def test_compare_partitions_locates_the_shape_and_the_entities_that_differ(shape_world, tmp_path, capsys):
    import rdflib
    from nsrag.cli import main
    from nsrag.constraints import ShapeAuditor
    data = rdflib.Graph(); data.parse(shape_world["nt"], format="nt"); sh = rdflib.Graph(); sh.parse(shape_world["ttl"], format="turtle")
    std = sorted(ShapeAuditor(data, sh).violating_entities())
    assert len(std) >= 1
    ns = "http://t.org/"
    lines = [f"!<{ns}shapes/FatherWithChild>({ns}{e})," for e in std[1:]] + [f"!<{ns}shapes/FatherWithChild>({ns}ghost_entity),"]      # one standard entity missing, one extra
    log = tmp_path / "t.log"; log.write_text("\n".join(lines) + "\n")
    main(["compare-partitions", "--kg", shape_world["nt"], "--shapes", shape_world["ttl"], "--copca-violated", str(log), "--out", str(tmp_path / "o")])
    row = pd.read_csv(tmp_path / "o" / "PARTITION_BY_SHAPE.csv").iloc[0]
    assert row["shape"] == "FatherWithChild" and row["standard"] == len(std) and row["log"] == len(std) and row["both"] == len(std) - 1
    assert row["only_standard"] == 1 and row["only_log"] == 1 and std[0] in row["examples_only_standard"] and "ghost_entity" in row["examples_only_log"]


def test_leakage_writes_the_exposure_descriptors(family, tmp_path):
    """The descriptor file says how many queries are exposed to a rule with |PCA_valid - PCA_invalid| > 0.1 (the only way P9 can change a ranking)."""
    from nsrag.cli import main
    ns = "http://t.org/"
    (tmp_path / "s.ttl").write_text(f"@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix ex: <{ns}> .\n<{ns}S> a sh:NodeShape ; sh:targetClass ex:Person ;\n"
                                    f"  sh:sparql [ sh:select \"SELECT $this WHERE {{ $this <{ns}spouse> ?o }}\" ] .\n")
    nt = tmp_path / "f.nt"
    lines = [f"<{ns}{s}> <{ns}{p}> <{ns}{o}> .\n" for s, p, o in family["triples"]] + [f"<{ns}{s}> <http://www.w3.org/1999/02/22-rdf-syntax-ns#type> <{ns}Person> .\n" for s in
             sorted({t[0] for t in family["triples"]})]
    nt.write_text("".join(lines))
    log = tmp_path / "v.log"; log.write_text(f"!<{ns}S>({ns}p0),\n")
    main(["leakage", "--kg", str(nt), "--e8", family["e8"], "--questions", family["questions"], "--shapes", str(tmp_path / "s.ttl"), "--copca-violated", str(log),
          "--boot", "20", "--out", str(tmp_path / "o")])
    d = pd.read_csv(tmp_path / "o" / "LEAKAGE_DESCRIPTORS.csv").iloc[0]
    assert d["queries"] == 6 and {"queries_exposed_to_a_discriminating_rule", "exposed_AND_2plus_candidates", "share_topic_entity_invalid"} <= set(d.index)
    assert {"2plus_candidates_NOT_all_tied_under_PCA", "2plus_candidates_ALL_tied_under_PCA", "queries_actionable (>=2 candidates, not all tied, exposed)"} <= set(d.index)
    assert 0 <= d["queries_exposed_to_a_discriminating_rule"] <= 6


# ------------------------------------------------------------------------------------------------ targets per shape, free ?this
def _two_shape_world(tmp_path, free_this_typo=False):
    import rdflib
    ns = "http://t.org/"
    nt = tmp_path / "w.nt"
    T = [("a1", "type", "A"), ("a2", "type", "A"), ("b1", "type", "B"), ("b1", "p", "z"), ("a1", "p", "z"), ("a2", "q", "w"), ("c1", "type", "A"), ("c1", "country", "k1"), ("a1", "country", "k2"),
         ("k1", "tz", "T1"), ("k2", "tz", "T1"), ("a2", "tz", "T1"), ("c1", "tz", "T1")]
    TYPE = "http://www.w3.org/1999/02/22-rdf-syntax-ns#type"
    nt.write_text("".join(f"<{ns}{s}> <{TYPE if p == 'type' else ns + p}> <{ns}{o}> .\n" for s, p, o in T))
    ttl = (f"@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix ex: <{ns}> .\n"
           f"<{ns}OnlyB> a sh:NodeShape ; sh:targetClass ex:B ; sh:sparql [ sh:select \"SELECT $this WHERE {{ $this <{ns}p> ?o }}\" ] .\n"
           f"<{ns}ForA> a sh:NodeShape ; sh:targetClass ex:A ; sh:sparql [ sh:select \"SELECT $this WHERE {{ $this <{ns}tz> ?t . ?c <{ns}tz> ?t . FILTER EXISTS {{ {'?this' if free_this_typo else '$this'} <{ns}country> ?c }} }}\" ] .\n")
    (tmp_path / "w.ttl").write_text(ttl)
    d = rdflib.Graph(); d.parse(str(nt), format="nt"); sh = rdflib.Graph(); sh.parse(str(tmp_path / "w.ttl"), format="turtle")
    return d, sh


def test_targets_are_per_shape_not_the_union_of_all_targeted_classes(tmp_path):
    from nsrag.constraints import ShapeAuditor
    d, sh = _two_shape_world(tmp_path)
    V = ShapeAuditor(d, sh).violations()
    # a1 (class A) matches the pattern of OnlyB (it has a `p` fact) but is NOT a target of OnlyB (class B only): it must not be reported for that shape
    assert ("OnlyB", "b1") in V and ("OnlyB", "a1") not in V


def test_free_this_inside_filter_exists_gives_a_superset_of_violations(tmp_path):
    """Trav-SHACL appears to have read the DB100K typo `?this` inside FILTER EXISTS as a free variable: the filter then holds more often, so MORE solutions (violations)."""
    from nsrag.constraints import ShapeAuditor
    d, sh = _two_shape_world(tmp_path, free_this_typo=True)
    tied = {f for s_, f in ShapeAuditor(d, sh).violations() if s_ == "ForA"}
    free = {f for s_, f in ShapeAuditor(d, sh, free_this=True).violations() if s_ == "ForA"}
    assert tied <= free and len(free) > len(tied)


# ------------------------------------------------------------------------------------------------ granularity of a rule-level score
def test_rule_level_scores_cannot_reorder_candidates_of_the_same_rule_but_different_rules_are_not_sufficient():
    """Necessary, not sufficient.  Same rule set -> same score under ANY rule-level score (P1, P9, ...), whatever the validity of the topic.
    Different rules -> a reordering is POSSIBLE; whether it happens depends on how PCA_valid / PCA_invalid order the rules for the status of the topic."""
    pca = np.array([0.9, 0.8]); pv = np.array([0.1, 0.9]); pi = np.array([0.9, 0.1])
    p1 = Policy("P1", np.ones(2, bool), pca)
    p9 = Policy("P9", np.ones(2, bool), (pv, pi))
    same_rule = {0: {"x", "y"}}                                              # two candidates derived by the SAME rule
    for inv in (False, True):
        a = candidate_scores(same_rule, p9, inv); b = candidate_scores(same_rule, p1, inv)
        assert a["x"] == a["y"] and b["x"] == b["y"]                         # tied before AND after: no reordering is possible
    two_rules = {0: {"x"}, 1: {"y"}}                                          # x from rule 0, y from rule 1: different rule sets
    order = lambda sc: sorted(sc, key=lambda c: -sc[c])
    assert order(candidate_scores(two_rules, p1, False)) == ["x", "y"]        # PCA: x first
    assert order(candidate_scores(two_rules, p9, False)) == ["y", "x"]        # topic VALID: PCA_valid reverses the order -> reordering happens
    assert order(candidate_scores(two_rules, p9, True)) == ["x", "y"]         # topic INVALID: same order as PCA -> possible but NOT realised


def test_pca_with_head_subject_anchor_differs_from_the_functional_anchor_only_for_object_functional_rules():
    """`pca` is anchored on the rule's functional variable (AMIE); `pca_subj` on the head subject (CoPCA).  They coincide when the functional variable IS the head subject.
    parent(a, b) => child(b, a).  Facts: parent(f1,c1), parent(f1,c2), parent(f2,c3), child(c1,f1).
      head-subject anchor (b): only c1 has a child fact -> 1 body pair, 1 supported -> 1.0
      head-object anchor (a): only f1 appears as the object of child -> pairs (f1,c1), (f1,c2); only (f1,c1) supported -> 0.5"""
    from nsrag.rules import copca_stats
    G = Graph({("f1", "parent", "c1"), ("f1", "parent", "c2"), ("f2", "parent", "c3"), ("c1", "child", "f1")})
    obj = copca_stats(G, [Rule(0, (("?a", "parent", "?b"),), ("?b", "child", "?a"), "?a", 0, 0, 0)], set())[0]
    sub = copca_stats(G, [Rule(1, (("?a", "parent", "?b"),), ("?b", "child", "?a"), "?b", 0, 0, 0)], set())[0]
    assert (obj.pca, obj.pca_subj) == (0.5, 1.0) and (sub.pca, sub.pca_subj) == (1.0, 1.0)


# ------------------------------------------------------------------------------------------------ a shape file for ANOTHER graph must be an error, not silent emptiness
def test_a_shape_file_that_does_not_match_the_graph_is_refused(family, tmp_path):
    """Bug of the 9 October batch: YAGO3-10 and DB100K were run with FrenchRoyalty's shapes; every shape-dependent step printed OK on empty results."""
    from nsrag.cli import main
    ns = "http://t.org/"
    nt = tmp_path / "f.nt"
    nt.write_text("".join(f"<{ns}{s}> <{ns}{p}> <{ns}{o}> .\n" for s, p, o in family["triples"]))
    ttl = tmp_path / "other.ttl"
    ttl.write_text(f"@prefix sh: <http://www.w3.org/ns/shacl#> .\n@prefix ex: <{ns}> .\n<{ns}S> a sh:NodeShape ; sh:targetClass ex:Thing ;\n"
                   f"  sh:sparql [ sh:select \"SELECT $this WHERE {{ $this <{ns}notInThisGraph> ?o }}\" ] .\n")
    with pytest.raises(SystemExit, match="does not match this graph"):
        main(["audit-shapes", "--kg", str(nt), "--e8", family["e8"], "--questions", family["questions"], "--shapes", str(ttl), "--out", str(tmp_path / "o")])


def test_batch_summary_flags_the_same_shapes_file_recorded_for_two_kgs(tmp_path):
    import json, subprocess, sys
    root = tmp_path / "b"; (root / "logs").mkdir(parents=True); (root / "results").mkdir()
    sha = "a" * 64
    entry = lambda kg: {f"{kg}.ttl (shapes)": {"path": f"/x/{kg}.ttl", "bytes": 10, "sha256": sha}}
    (root / "MANIFEST.json").write_text(json.dumps({"python": "3", "libraries": {}, "code_hash": "h", "kgs": {"K1": entry("K1"), "K2": entry("K2")}}))
    (root / "STATUS.tsv").write_text("step\tstatus\texit_code\tseconds\tstarted_at\tfinished_at\texpected_output\tcommand\nK1_x\tOK\t0\t1\t2026-01-01T00:00:00\t2026-01-01T00:00:01\t-\tc\n")
    subprocess.run([sys.executable, str(__import__("pathlib").Path(__file__).resolve().parents[1] / "examples" / "summarize_audit_batch.py"), str(root)], check=True, capture_output=True)
    assert "SAME SHAPES FILE" in (root / "SUMMARY.md").read_text()


def _confirm_dir(root, kg, pv, seed=2027, n=None):
    import json, pandas as pd
    d = root / "results" / kg / "fusion_confirm"; d.mkdir(parents=True)
    rows = [{"contrast": c, "d": 0.02 if p < 0.05 else 0.0005, "ci_lo": 0.01 if p < 0.05 else -0.001, "ci_hi": 0.03 if p < 0.05 else 0.002, "p": p}
            for c, p in zip(["F1 - F0  estimator", "F4 - F3  validity", "F4 - F4p  placebo", "F5 - F3  DeltaSHACL", "F3 - P1  fusion"], pv)]
    pd.DataFrame(rows).to_csv(d / "FUSION_PROBE.csv", index=False)
    (d / "FUSION_META.json").write_text(json.dumps({"seed": seed, "n_questions": n or {"FrenchRoyalty": 1500}.get(kg, 3000)}))


def _run_confirm(root, *extra):
    import subprocess, sys
    from pathlib import Path
    return subprocess.run([sys.executable, str(Path(__file__).resolve().parents[1] / "examples" / "fusion_confirmatory.py"), str(root), *extra], capture_output=True, text=True)


def test_fusion_confirmatory_full_family_applies_holm_over_15_contrasts(tmp_path):
    import pandas as pd
    for kg, pv in (("FrenchRoyalty", [0.0001, 0.40, 0.30, 0.20, 0.0002]), ("DB100K", [0.0002, 0.04, 0.50, 0.60, 0.70]), ("YAGO3-10", [0.9, 0.9, 0.9, 0.9, 0.9])):
        _confirm_dir(tmp_path, kg, pv)
    r = _run_confirm(tmp_path); assert r.returncode == 0, r.stderr
    R = pd.read_csv(tmp_path / "FUSION_CONFIRMATORY.csv"); assert len(R) == 15 and (R.family == "full pre-declared family (15)").all()
    v = R[(R.kg == "DB100K") & (R.contrast == "F4 - F3")].iloc[0]
    assert v.p == 0.04 and v.p_holm > 0.05 and not bool(v.supported)                    # p = 0.04 raw does NOT survive the 15-test family
    assert bool(R[(R.kg == "FrenchRoyalty") & (R.contrast == "F1 - F0")].iloc[0].supported)


def test_fusion_confirmatory_refuses_an_incomplete_or_undeclared_family(tmp_path):
    import shutil
    _confirm_dir(tmp_path, "DB100K", [0.01] * 5); _confirm_dir(tmp_path, "YAGO3-10", [0.01] * 5)
    r = _run_confirm(tmp_path); assert r.returncode != 0 and "missing KGs ['FrenchRoyalty']" in r.stderr                    # a KG is missing: nothing computed
    r = _run_confirm(tmp_path, "--kgs", "DB100K", "YAGO3-10"); assert r.returncode == 0 and "LIMITED FAMILY" in r.stdout    # limited family only when requested, and labelled
    _confirm_dir(tmp_path, "FrenchRoyalty", [0.01] * 5, seed=2026, n=1200)                                                # the author's script test must not enter the family
    r = _run_confirm(tmp_path); assert r.returncode != 0 and "differ from the declared seed" in r.stderr
    shutil.rmtree(tmp_path / "results" / "FrenchRoyalty"); _confirm_dir(tmp_path, "Other", [0.01] * 5)
    r = _run_confirm(tmp_path); assert r.returncode != 0 and "unexpected KGs ['Other']" in r.stderr
