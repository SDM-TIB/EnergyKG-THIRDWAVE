import json

import numpy as np
import pytest

from nsrag.kg import Graph, IdMask, incomplete_graph, load_queries, local_name, read_triples, sample_random_heldout, to_graphml
from nsrag.rules import Rule, amie_metrics, derive, index_by_head, load_rules, rescore, solve
from nsrag.symbolic import Deriver, Policy, alternative_evidence_coverage, candidate_scores, evaluate, rank_of, standard_policies


# ------------------------------------------------------------------------------------------------ kg
def test_local_name_matches_the_v20_canonicalisation():
    assert local_name("<http://a.org/x/Louis_XI>") == "Louis_XI"
    assert local_name("http://a.org/ns#child") == "child"
    assert local_name("Q123") == "Q123" and local_name('"male"') == '"male"'


def test_read_triples_nt_and_tsv(family, tmp_path):
    G = Graph(read_triples(family["kg"]))
    assert ("p0", "parent", "c01") in G and len(G) == len(set(family["triples"]))
    tsv = tmp_path / "x.tsv"; tsv.write_text("a\tr\tb\nc\tr\td\n")
    assert read_triples(str(tsv)) == {("a", "r", "b"), ("c", "r", "d")}


def test_graph_indices_are_canonical_and_immutable(family):
    G = Graph(read_triples(family["kg"]))
    assert G.rel["child"] == sorted(G.rel["child"])
    G2 = G.without(family["heads"])
    assert len(G2) == len(G) - 6 and len(G) == len(set(family["triples"]))
    assert G.neighbourhood({"p0"}, 1) >= {"p0", "c01", "c02", "q0"}


def test_incomplete_graph_removes_exactly_the_query_heads(family):
    G = Graph(read_triples(family["kg"])); Q = load_queries(family["questions"], G)
    GI = incomplete_graph(G, Q)
    assert all(q.head in G and q.head not in GI for q in Q) and len(GI) == len(G) - len(Q)
    assert Q[0].gold == frozenset({"p0"}) and Q[0].text.startswith("Who is")


def test_random_heldout_is_reproducible_and_only_uses_head_relations(family):
    G = Graph(read_triples(family["kg"]))
    a = sample_random_heldout(G, {"child"}, 8, seed=1); b = sample_random_heldout(G, {"child"}, 8, seed=1); c = sample_random_heldout(G, {"child"}, 8, seed=2)
    assert [q.head for q in a] == [q.head for q in b] and [q.head for q in a] != [q.head for q in c]
    assert {q.relation for q in a} == {"child"} and len({q.head for q in a}) == 8


def test_id_mask_is_stable_injective_and_keeps_relations():
    m = IdMask(seed=3); ents = [f"E{i}" for i in range(2000)]
    ids = [m.entity(e) for e in ents]
    assert len(set(ids)) == len(ents) and ids == [IdMask(seed=3).entity(e) for e in ents]
    assert m.fact(("a", "child", "b"))[1] == "child" and m.unmask(m.entity("a")) == "a"
    assert IdMask(enabled=False).entity("Louis_XI") == "Louis_XI" and IdMask(seed=4).entity("a") != m.entity("a")


def test_graphml_has_the_attributes_digimon_expects(family, tmp_path):
    import networkx as nx
    G = Graph(read_triples(family["kg"])); p = tmp_path / "g.graphml"; to_graphml(G, str(p))
    X = nx.read_graphml(p)
    n = next(iter(X.nodes(data=True)))[1]; e = next(iter(X.edges(data=True)))[2]
    assert {"entity_name", "entity_type", "description", "source_id"} <= set(n)
    assert {"src_id", "tgt_id", "relation_name", "weight", "description", "source_id"} <= set(e)


# ------------------------------------------------------------------------------------------------ rules
def test_amie_metrics_by_hand():
    G = Graph({("p1", "parent", "c1"), ("p1", "parent", "c2"), ("p2", "parent", "c3"), ("c1", "child", "p1"), ("c2", "child", "p1"), ("c4", "child", "p9")})
    rule = Rule(0, (("?x", "parent", "?y"),), ("?y", "child", "?x"), "?y", 0, 0, 0)
    # body pairs (x,y): (p1,c1) (p1,c2) (p2,c3); head (y child x) holds for 2; the functional variable ?y has a child fact for c1, c2 only
    assert amie_metrics(G, rule) == (2, 3, 2)
    assert rescore(G, [rule]).iloc[0]["pca"] == 1.0
    assert amie_metrics(G, rule, max_bindings=1) is None                          # budget exhausted is reported, not silently truncated


def test_solve_is_deterministic_and_complete():
    G = Graph({("a", "r", "b"), ("a", "r", "c"), ("b", "s", "d"), ("c", "s", "d"), ("c", "s", "e")})
    atoms = (("?x", "r", "?y"), ("?y", "s", "?z"))
    out = sorted((e["?x"], e["?y"], e["?z"]) for e in solve(G, atoms, {}, [10**6]))
    assert out == [("a", "b", "d"), ("a", "c", "d"), ("a", "c", "e")]


def test_load_rules_and_derive(family):
    R = load_rules(family["e8"]); G = Graph(read_triples(family["kg"])).without(family["heads"])
    assert len(R) == 3 and R[0].head == ("?b", "child", "?a") and R[0].pca == 0.9 and R[0].pv == 0.8
    d = derive(G, R, index_by_head(R), "c01", "child")
    assert d == {0: {"p0"}}                                                        # the removed head is recovered from parent(p0, c01)


# ------------------------------------------------------------------------------------------------ symbolic
def test_rank_of_ties_and_miss():
    assert rank_of({"a": 1.0, "b": 0.5}, "b") == 2 and rank_of({"a": 1.0, "b": 1.0}, "a") == 1.5 and rank_of({"a": 1.0}, "z") is None


def test_candidate_scores_max_aggregation_and_selection():
    pol = Policy("t", np.array([True, False, True]), np.array([0.9, 0.99, 0.5]))
    sc = candidate_scores({0: {"x", "y"}, 1: {"x"}, 2: {"y", "z"}}, pol, False, exclude={"z"})
    assert sc == {"x": 0.9, "y": 0.9}                                              # rule 1 is not selected, z is excluded, max over rules


def test_entity_conditional_score_switches_with_validity():
    pol = Policy("c", np.ones(1, bool), (np.array([0.8]), np.array([0.2])))
    assert candidate_scores({0: {"x"}}, pol, False)["x"] == 0.8 and candidate_scores({0: {"x"}}, pol, True)["x"] == 0.2


def test_evaluate_counts_a_missing_answer_as_zero_and_recovers_the_removed_head(family):
    G = Graph(read_triples(family["kg"])); R = load_rules(family["e8"]); Q = load_queries(family["questions"], G)
    der = Deriver(G.without({q.head for q in Q}), R)
    pol = standard_policies(R, tau=0.4)
    T = evaluate(Q, der, pol, reference=next(n for n in pol if n.startswith("P1 ")), boot=200).set_index("policy")
    p1 = T.loc[next(n for n in T.index if n.startswith("P1 "))]
    assert p1["coverage"] == 1.0 and p1["Hits@1"] == 1.0 and p1["MRR"] == 1.0
    none = Policy("none", np.zeros(3, bool), np.zeros(3))
    z = evaluate(Q, der, {"P1 ref": standard_policies(R)[next(n for n in pol if n.startswith("P1 "))], "none": none}, reference="P1 ref", boot=200).set_index("policy")
    assert z.loc["none", "coverage"] == 0.0 and z.loc["none", "MRR"] == 0.0           # coverage is already inside MRR


def test_alternative_evidence_coverage(family):
    G = Graph(read_triples(family["kg"])); R = load_rules(family["e8"]); Q = load_queries(family["questions"], G)
    GI = G.without({q.head for q in Q}); der = Deriver(GI, R); p = standard_policies(R)[next(n for n in standard_policies(R) if n.startswith("P1 "))]
    assert alternative_evidence_coverage(Q, der, p, exclude_known=lambda q: set(GI.sp[(q.topic, q.relation)]))["AEC"] == 1.0
