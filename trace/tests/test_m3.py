"""M3: preparation of the AMIE inputs, conversion of the raw AMIE output, canonical comparison of rule sets, replay of the candidate generator."""
import json

import pytest

from nsrag import m3

NS = "http://x.org/"
RAW = """Rule\tHead Coverage\tStd Confidence\tPCA Confidence\tPositive Examples\tBody size\tPCA Body size\tFunctional variable
?a  knows  ?b   => ?a  friend  ?b\t0.8\t0.7\t0.9\t8\t10\t9\t?a
?x  worksWith  ?y   => ?x  friend  ?y\t0.2\t0.3\t0.3\t2\t6\t6\t?x
Mining done in 0.5 s
Total time 1.2 s
2 rules mined.
"""
RAW_RENAMED = """Rule\tHead Coverage\tStd Confidence\tPCA Confidence\tPositive Examples\tBody size\tPCA Body size\tFunctional variable
?q  knows  ?r   => ?q  friend  ?r\t0.8\t0.7\t0.85\t8\t10\t9\t?q
?a  likes  ?b   => ?a  friend  ?b\t0.5\t0.5\t0.6\t5\t10\t9\t?a
"""


@pytest.fixture
def toy(tmp_path):
    triples = []
    for i in range(30):
        triples += [(f"p{i}", "knows", f"p{(i + 1) % 30}"), (f"p{i}", "friend", f"p{(i + 1) % 30}")]
    for i in range(10):
        triples.append((f"p{i}", "worksWith", f"p{(i + 5) % 30}"))
    nt = tmp_path / "kg.nt"; nt.write_text("".join(f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n" for s, p, o in triples))
    Q = [{"question_id": f"Q{i}", "question": "?", "topic_entity": f"p{i}", "relation": "friend", "hard_answer": f"p{(i + 1) % 30}", "head": [f"p{i}", "friend", f"p{(i + 1) % 30}"]} for i in range(5)]
    qj = tmp_path / "test_questions.json"; qj.write_text(json.dumps(Q))
    return nt, qj, tmp_path


def test_prepare_removes_exactly_the_test_heads_and_records_hashes(toy):
    nt, qj, tmp = toy
    man = m3.prepare(str(nt), str(qj), tmp / "in", "TOY")
    full = (tmp / "in" / "TOY_full.tsv").read_text().splitlines(); amp = (tmp / "in" / "TOY_amputated.tsv").read_text().splitlines()
    assert man["removed_test_heads"] == 5 and len(full) - len(amp) == 5 and len(man["kg_sha256"]) == 64
    assert "p0\tfriend\tp1" in full and "p0\tfriend\tp1" not in amp and "p7\tfriend\tp8" in amp


def test_prepare_refuses_a_test_head_that_is_not_in_the_graph(toy):
    nt, qj, tmp = toy
    Q = json.loads(qj.read_text()); Q[0]["head"] = ["nobody", "friend", "nobody2"]; qj.write_text(json.dumps(Q))
    with pytest.raises(SystemExit):
        m3.prepare(str(nt), str(qj), tmp / "in", "TOY")


def test_convert_keeps_rules_drops_log_lines_and_leaves_copca_columns_empty(tmp_path):
    raw = tmp_path / "raw.txt"; raw.write_text(RAW)
    r = m3.convert_amie(str(raw), tmp_path / "a.csv")
    assert r["rules"] == 2 and r["lines_skipped"] >= 3
    from nsrag.rules import load_rules
    rules = load_rules(str(tmp_path / "a.csv"), nan_policy="pca")
    assert len(rules) == 2 and rules[0].pca == 0.9 and rules[0].head == ("?a", "friend", "?b")


def test_compare_ignores_variable_names_and_counts_common_only_a_only_b(tmp_path):
    (tmp_path / "r1.txt").write_text(RAW); (tmp_path / "r2.txt").write_text(RAW_RENAMED)
    m3.convert_amie(str(tmp_path / "r1.txt"), tmp_path / "a.csv"); m3.convert_amie(str(tmp_path / "r2.txt"), tmp_path / "b.csv")
    c = m3.compare(tmp_path / "a.csv", tmp_path / "b.csv", label_a="F", label_b="A")
    al = c["all_rules"]
    assert al["common"] == 1 and al["only_a"] == 1 and al["only_b"] == 1 and al["jaccard"] == round(1 / 3, 4) and al["mean_abs_pca_difference_on_common"] == 0.05
    hi = c["pca_ge_0.4"]                                                   # only the rules with PCA >= 0.4 count: knows=>friend (both sets) and likes=>friend (B); worksWith=>friend (0.3) is out
    assert hi["rules_a"] == 1 and hi["rules_b"] == 2 and hi["common"] == 1


def test_replay_gives_a_candidate_only_when_a_rule_of_the_set_applies(toy):
    nt, qj, tmp = toy
    (tmp / "r1.txt").write_text(RAW); m3.convert_amie(str(tmp / "r1.txt"), tmp / "full.csv")
    empty = tmp / "empty.txt"; empty.write_text("Rule\tHead Coverage\tStd Confidence\tPCA Confidence\tPositive Examples\tBody size\tPCA Body size\tFunctional variable\n"); m3.convert_amie(str(empty), tmp / "none.csv")
    rep = m3.replay(str(nt), str(qj), {"F": str(tmp / "full.csv"), "N": str(tmp / "none.csv")}, cap=100)
    assert rep["N"]["with_a_candidate"] == 0 and rep["F"]["rules_pca_ge_tau"] >= 1
    assert rep["F"]["answer_entity_in_a_candidate"] == 0                    # the hidden head itself is never a candidate
    assert rep["pairwise_identical_candidate_lists"]["F|N"] <= 5


def test_replay_never_uses_a_removed_fact_and_never_proposes_a_hidden_head(tmp_path):
    """Non-leak: friend(p_i,p_i+1) exists for all i; knows(p_i,p_i+1) only for i<20.  Rule friend => knows.  Questions hide friend(p20..p23, ...).
    Under a leak (proof or proposal using the hidden friend fact) the candidate knows(p20,p21) would appear for topic p20; on GI it must not."""
    triples = [(f"p{i}", "friend", f"p{(i + 1) % 30}") for i in range(30)] + [(f"p{i}", "knows", f"p{(i + 1) % 30}") for i in range(20)]
    nt = tmp_path / "kg.nt"; nt.write_text("".join(f"<{NS}{s}> <{NS}{p}> <{NS}{o}> .\n" for s, p, o in triples))
    Q = [{"question_id": f"Q{i}", "question": "?", "topic_entity": f"p{i}", "relation": "friend", "hard_answer": f"p{i + 1}", "head": [f"p{i}", "friend", f"p{i + 1}"]} for i in range(20, 24)]
    Q.append({"question_id": "QPOS", "question": "?", "topic_entity": "p26", "relation": "friend", "hard_answer": "p6", "head": ["p5", "friend", "p6"]})
    qj = tmp_path / "q.json"; qj.write_text(json.dumps(Q))
    raw = tmp_path / "r.txt"; raw.write_text("Rule\tHead Coverage\tStd Confidence\tPCA Confidence\tPositive Examples\tBody size\tPCA Body size\tFunctional variable\n?a  friend  ?b   => ?a  knows  ?b\t0.9\t0.9\t0.9\t20\t22\t22\t?a\n")
    m3.convert_amie(str(raw), tmp_path / "f.csv")
    rep = m3.replay(str(nt), str(qj), {"F": str(tmp_path / "f.csv")}, cap=100)
    for r in (rep, rep["sensitivity_grounding_on_complete_graph"]):
        assert r["F"]["with_a_candidate"] == 1                                # only QPOS (p26: friend(p26,p27) is in GI); p20..p23: the friend fact is hidden, no proof on GI
        assert r["F"]["answer_entity_in_a_candidate"] == 0
    assert rep["grounding_graph"].startswith("incomplete")
