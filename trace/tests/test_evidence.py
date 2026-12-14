"""Gate G-a: the evidence generator ported from the v20 campaign (nsrag/evidence.py)."""
import os
import pytest
from nsrag.evidence import build_indexes, ns_retrieve_like, prove_goal, rules_by_head_relation


def _rule(rid, head, body, pca=0.9, text=None):
    return {"rule_id": rid, "text": text or (" ".join(" ".join(a) for a in body) + " => " + " ".join(head)), "head": head, "body": body, "pca_confidence": pca}


def _by_rel(*rules):
    out = {}
    for r in rules:
        out.setdefault(r["head"][1], []).append(r)
    return out


def _grounding(rule, head):
    return {"rule_id": rule["rule_id"], "rule_text": rule["text"], "pca_confidence": rule["pca_confidence"], "body": rule["body"], "head": head}


def test_guard_excludes_every_removed_head_known_facts_and_unprovable_heads_and_orders_the_target_relation_first():
    r0 = _rule("R0", ("?a", "child", "?b"), [("?b", "parent", "?a")], pca=0.95)
    r1 = _rule("R1", ("?a", "knows", "?b"), [("?a", "parent", "?b")], pca=0.80)
    r2 = _rule("R2", ("?a", "likes", "?b"), [("?a", "enemy", "?b")], pca=0.99)
    GI = {("Y", "parent", "X"), ("X", "parent", "Z"), ("X", "owns", "k")}
    idx = build_indexes(GI); rbr = _by_rel(r0, r1, r2)
    G = [_grounding(r0, ("X", "child", "Y")), _grounding(r1, ("X", "knows", "Z")), _grounding(r2, ("X", "likes", "W")), _grounding(r1, ("X", "owns", "k"))]
    got = ns_retrieve_like("X", GI, idx, G, rbr, target_relation="knows", exclude_heads={("X", "child", "Y")})
    heads = [c["head"] for c in got]
    assert ("X", "child", "Y") not in heads                  # excluded: a removed (test) head is NEVER a candidate, whatever question it belongs to
    assert ("X", "likes", "W") not in heads                  # grounded but UNPROVABLE on the incomplete graph (no `enemy` fact)
    assert ("X", "owns", "k") not in heads                   # already in the incomplete graph: not a candidate
    assert heads == [("X", "knows", "Z")]
    g2 = ns_retrieve_like("X", GI, idx, G, rbr, target_relation="knows", exclude_heads=None)
    assert [c["head"] for c in g2] == [("X", "knows", "Z"), ("X", "child", "Y")]      # without the guard the removed head IS proposed; the TARGET relation (knows) comes first, then PCA
    assert [c["head"] for c in ns_retrieve_like("X", GI, idx, G, rbr, target_relation="child", exclude_heads=None)] == [("X", "child", "Y"), ("X", "knows", "Z")]   # target child first


def test_a_rule_cannot_be_reused_inside_its_own_proof():
    """`proof` has ONE ENTRY PER BODY ATOM (a two-atom rule gives two entries with the same rule id).  What is forbidden is using the rule again inside the proof of one of its own body atoms."""
    r = _rule("R", ("?a", "anc", "?b"), [("?a", "anc", "?c"), ("?c", "anc", "?b")])
    idx = build_indexes({("A", "anc", "B"), ("B", "anc", "C"), ("C", "anc", "D")})
    two_hops = prove_goal(("A", "anc", "C"), idx, _by_rel(r), max_depth=3)
    assert two_hops and [x["rule_id"] for x in two_hops[0]["proof"]] == ["R", "R"]            # A anc B and B anc C are direct facts: two body atoms, one rule application
    assert prove_goal(("A", "anc", "D"), idx, _by_rel(r), max_depth=3) == []                  # it would need R again inside R's own proof: refused, so no infinite recursion
    assert prove_goal(("A", "anc", "B"), idx, _by_rel(r), max_depth=3)[0]["proof"] == []     # a direct fact is a proof of depth 0


def test_join_truncation_makes_the_proof_depend_on_the_index_order_unless_the_cap_is_large():
    """The v20 generator keeps at most 20 results per body atom, in the order of its fact index.  With a small cap, the same data and rules give a proof or none depending on that order."""
    rule = _rule("R", ("?a", "rel", "Yes"), [("?f", "rel", "Yes"), ("?a", "sp", "?f")])
    facts = [(f"f{i:02d}", "rel", "Yes") for i in range(30)] + [("A", "sp", "f29")]
    asc = build_indexes(sorted(facts)); desc = build_indexes(sorted(facts, reverse=True))
    rbr = _by_rel(rule)
    assert prove_goal(("A", "rel", "Yes"), asc, rbr, max_depth=3, max_proofs=3) == []            # f29 is not among the first 3 matches of the first atom
    assert prove_goal(("A", "rel", "Yes"), desc, rbr, max_depth=3, max_proofs=3) != []           # reversed order: it is
    assert prove_goal(("A", "rel", "Yes"), asc, rbr, max_depth=3, max_proofs=100) != []          # a large cap removes the order dependence
    assert [c["head"] for c in ns_retrieve_like("A", set(facts), asc, [_grounding(rule, ("A", "rel", "Yes"))], rbr, max_proofs=100)] == [("A", "rel", "Yes")]


def test_sorted_index_makes_the_generator_deterministic():
    rule = _rule("R", ("?a", "rel", "Yes"), [("?f", "rel", "Yes"), ("?a", "sp", "?f")])
    facts = {(f"f{i:02d}", "rel", "Yes") for i in range(30)} | {("A", "sp", "f29")}
    runs = {tuple(c["proof_count"] for c in ns_retrieve_like("A", facts, build_indexes(sorted(facts)), [_grounding(rule, ("A", "rel", "Yes"))], _by_rel(rule))) for _ in range(5)}
    assert len(runs) == 1


@pytest.mark.skipif(not (os.environ.get("NSRAG_V20_ARTIFACTS") and os.environ.get("NSRAG_V20_CHECKPOINTS") and os.environ.get("NSRAG_FR_KG") and os.environ.get("NSRAG_FR_E8")), reason="needs the v20 artifacts and checkpoints of FrenchRoyalty")
def test_equivalence_with_the_recorded_v20_contexts_on_frenchroyalty(tmp_path):
    from nsrag.cli import main
    main(["evidence-equivalence", "--kg", os.environ["NSRAG_FR_KG"], "--e8", os.environ["NSRAG_FR_E8"], "--artifacts", os.environ["NSRAG_V20_ARTIFACTS"], "--checkpoints", os.environ["NSRAG_V20_CHECKPOINTS"],
          "--name", "FrenchRoyalty", "--orderings", "3", "--out", str(tmp_path)])
    import json
    d = json.load(open(tmp_path / "EQUIVALENCE_REPORT.json"))
    assert d["rules"]["same_texts_same_order"] and d["rules"]["max_abs_pca_difference"] == 0.0 and d["rules"]["pool_v20"] == d["rules"]["pool_nsrag"]
    m = d["modes_against_v20"]["sorted_index_cap_20"]
    assert m["questions_with_missing_candidates"] == 0 and m["answer_entity_in_a_candidate"] == d["v20_answer_entity_in_a_candidate"]


@pytest.mark.skipif(not (os.environ.get("NSRAG_V20_ARTIFACTS") and os.environ.get("NSRAG_V20_CHECKPOINTS") and os.environ.get("NSRAG_FR_KG") and os.environ.get("NSRAG_FR_E8")), reason="needs the v20 artifacts and checkpoints of FrenchRoyalty")
def test_every_difference_with_v20_is_explained_by_the_join_truncation(tmp_path):
    """The candidates v20 lost are provable (present for EVERY index ordering without truncation) and absent for most orderings under the 20-result cap."""
    from nsrag.cli import main
    import json
    main(["evidence-equivalence", "--kg", os.environ["NSRAG_FR_KG"], "--e8", os.environ["NSRAG_FR_E8"], "--artifacts", os.environ["NSRAG_V20_ARTIFACTS"], "--checkpoints", os.environ["NSRAG_V20_CHECKPOINTS"],
          "--name", "FrenchRoyalty", "--orderings", "1", "--caps", "20", "--explain", "6", "--out", str(tmp_path)])
    E = json.load(open(tmp_path / "EQUIVALENCE_REPORT.json"))["explain_differences_with_v20"]
    assert E and all(c2k == e["orderings"] for e in E.values() for c2k in e["extra_present_cap2000"].values())          # provable whatever the order
    assert any(c20 < e["orderings"] for e in E.values() for c20 in e["extra_present_cap20"].values())                  # but lost under the cap for some orderings
